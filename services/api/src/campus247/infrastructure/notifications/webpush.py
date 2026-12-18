"""Web Push without a third-party push library: VAPID (RFC 8292) and message encryption (RFC 8291, aes128gcm / RFC 8188).

Only `cryptography` and `httpx`, both already pinned. The private VAPID key stays in the runtime state directory; the push
service sees an encrypted payload it cannot read.
"""
from __future__ import annotations

import base64
import json
import os
import struct
import time
from pathlib import Path
from urllib.parse import urlsplit

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cryptography.hazmat.primitives.asymmetric import ec

# `cryptography` is imported where a key or a message is handled, not with the module: Web Push is optional and off by
# default, and the API imports this module at startup (a runtime without the package failed to start, 2026-12-15).

RECORD_SIZE = 4096
# Push services of the major browsers. The server only ever posts to these hosts, so a subscription cannot point it at
# an internal address (SSRF).
ALLOWED_PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "push.services.mozilla.com",
                      "web.push.apple.com", ".push.apple.com", ".notify.windows.com")


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def allowed_endpoint(endpoint: str) -> bool:
    try:
        parts = urlsplit(endpoint)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return (parts.scheme == "https" and parts.port in (None, 443) and not parts.username and len(endpoint) <= 1000
            and any(host == h or (h.startswith(".") and host.endswith(h)) for h in ALLOWED_PUSH_HOSTS))


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    from cryptography.hazmat.primitives import hashes, hmac
    h = hmac.HMAC(salt, hashes.SHA256())
    h.update(ikm)
    prk = h.finalize()
    h = hmac.HMAC(prk, hashes.SHA256())
    h.update(info + b"\x01")
    return h.finalize()[:length]


def _public_bytes(key: ec.EllipticCurvePublicKey) -> bytes:
    from cryptography.hazmat.primitives import serialization
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def encrypt(payload: bytes, p256dh: str, auth: str, *, salt: bytes | None = None,
            server_key: ec.EllipticCurvePrivateKey | None = None) -> bytes:
    """One aes128gcm record for the subscriber's keys (RFC 8291 §3.4)."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    ua_public = unb64u(p256dh)
    auth_secret = unb64u(auth)
    if len(ua_public) != 65 or ua_public[0] != 4 or len(auth_secret) != 16:
        raise ValueError("invalid subscription keys")
    if len(payload) > RECORD_SIZE - 17 - 1 - 86:
        raise ValueError("payload too large for one record")
    server_key = server_key or ec.generate_private_key(ec.SECP256R1())
    as_public = _public_bytes(server_key.public_key())
    shared = server_key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public))
    ikm = _hkdf(auth_secret, shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    body = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return salt + struct.pack("!IB", RECORD_SIZE, len(as_public)) + as_public + body


class VapidKey:
    """The server's VAPID key pair, created once in the state directory with owner-only permissions."""

    def __init__(self, path: Path):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        self.path = Path(path)
        if not self.path.is_file():
            key = ec.generate_private_key(ec.SECP256R1())
            pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
            # Every API worker starts with the same state directory: write a private file, then link it into place in
            # one step. A worker that loses the race reads the winner's complete key instead of failing to start.
            temp = self.path.with_name(f".{self.path.name}.{os.getpid()}.{os.urandom(4).hex()}")
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(pem)
                try:
                    os.link(temp, self.path)
                except FileExistsError:
                    pass
            finally:
                temp.unlink(missing_ok=True)
        self.key = serialization.load_pem_private_key(self.path.read_bytes(), password=None)
        if not isinstance(self.key, ec.EllipticCurvePrivateKey):
            raise ValueError("VAPID key must be an EC P-256 key")
        self.public_key = b64u(_public_bytes(self.key.public_key()))

    def authorization(self, endpoint: str, subject: str, *, now: int | None = None) -> str:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
        parts = urlsplit(endpoint)
        claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(now or time.time()) + 12 * 3600, "sub": subject}
        signing_input = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode()) + "." + \
            b64u(json.dumps(claims, separators=(",", ":")).encode())
        r, s = decode_dss_signature(self.key.sign(signing_input.encode(), ec.ECDSA(hashes.SHA256())))
        token = signing_input + "." + b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
        return f"vapid t={token}, k={self.public_key}"


class HttpPushSender:
    def __init__(self, vapid: VapidKey, subject: str, client=None, ttl_seconds: int = 86400):
        import httpx
        self.vapid, self.subject, self.ttl = vapid, subject, ttl_seconds
        self.client = client or httpx.AsyncClient(timeout=10.0, trust_env=False, follow_redirects=False)

    async def send(self, endpoint: str, p256dh: str, auth: str, payload: bytes) -> int:
        if not allowed_endpoint(endpoint):
            return 400
        body = encrypt(payload, p256dh, auth)
        response = await self.client.post(endpoint, content=body, headers={
            "Authorization": self.vapid.authorization(endpoint, self.subject), "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream", "TTL": str(self.ttl), "Urgency": "normal"})
        return response.status_code
