"""Explicit owner-designated local identity; no university directory claims."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import UTC, datetime
from typing import Any

from campus247.infrastructure.identity.token_codec import decode_segment
from campus247.ports.identity import IdentityContext, IdentityRole

ISSUER = "urn:campus247:issuer:local-owner"


class LocalOwnerIdentityAdapter:
    limit_attempts = True  # LocalCampusIdentityAdapter turns this off when the shared count by name and address is in use

    def __init__(self, path, tenant):
        self.path, self.tenant = path, tenant
        # Failed attempts per username over the last minute. Per username, not one shared counter: unknown usernames
        # end here too, so a shared counter let anyone lock the owner out with five wrong guesses a minute.
        self._attempts: dict[str, list[float]] = {}
        self.overlay: Any = None  # AccountOverlay: a password a contributor changed on the web; never the owner's

    def directory(self):
        value = json.loads(self.path.read_text(encoding="utf-8"))
        if value["tenant"] != self.tenant or value["issuer"] != ISSUER:
            raise ValueError("Local identity scope mismatch")
        return value

    def authenticate(self, username, password):
        now = time.monotonic()
        self._attempts = {name: recent for name, attempts in self._attempts.items()
                          if (recent := [at for at in attempts if now - at < 60])}
        attempts = self._attempts.setdefault(username, [])
        if self.limit_attempts and len(attempts) >= 5:
            raise ValueError("Login rate limited")
        attempts.append(now)
        value = self.directory()

        # Contributors are provisioned by the owner in the same identity file (scripts/provision_knowledge_contributor.py).
        # Exactly one password hash per attempt, whether the name exists or not (unknown names end here too): one hash per
        # stored account made the answer to an unknown name slower with every contributor, which told real names apart.
        principals = [(value["owner_id"], value), *((entry["id"], entry) for entry in value.get("contributors", []))]
        subject, entry = next(((who, entry) for who, entry in principals
                               if hmac.compare_digest(username.encode(), entry["username"].encode())), (None, value))
        if subject is not None and entry is not value and self.overlay is not None:
            entry = self.overlay.entry(entry, subject)
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(entry["salt"]), n=16384, r=8, p=1).hex()
        if subject is None or not hmac.compare_digest(actual, entry["password_hash"]):
            raise ValueError("Invalid credentials")
        self._attempts.pop(username, None)
        return self.mint_token(subject)

    def _principals(self, value):
        return {value["owner_id"], value["agent_id"], *(entry["id"] for entry in value.get("contributors", []))}

    def mint_token(self, subject, ttl_seconds=3600):
        value = self.directory()
        if subject not in self._principals(value):
            raise ValueError("Unknown local principal")
        now = int(datetime.now(UTC).timestamp())
        payload = {"sub": subject, "iss": ISSUER, "tenant": self.tenant, "iat": now,
                   "exp": now + min(ttl_seconds, 3600), "jti": secrets.token_urlsafe(24)}
        encoded = base64.urlsafe_b64encode(json.dumps(payload, sort_keys=True).encode()).decode()
        signature = hmac.new(bytes.fromhex(value["signing_key"]), encoded.encode(), hashlib.sha256).digest()
        return encoded + "." + base64.urlsafe_b64encode(signature).decode()

    def resolve_token(self, token):
        value = self.directory()
        payload, signature = token.split(".")
        expected = hmac.new(bytes.fromhex(value["signing_key"]), payload.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, decode_segment(signature)):
            raise ValueError("Invalid signature")
        claims = json.loads(decode_segment(payload))
        now = int(datetime.now(UTC).timestamp())
        if (claims["iss"] != ISSUER or claims["tenant"] != self.tenant or claims["exp"] <= now
            or claims["iat"] > now or claims["exp"] - claims["iat"] > 3600
            or claims["sub"] not in self._principals(value)):
            raise ValueError("Invalid local session")
        agent = claims["sub"] == value["agent_id"]
        contributor = next((entry for entry in value.get("contributors", []) if entry["id"] == claims["sub"]), None)
        roles = (IdentityRole.KNOWLEDGE_CONTRIBUTOR,) if contributor else (IdentityRole.KNOWLEDGE_ADMIN,)
        name = (contributor.get("display_name") or "Người đóng góp tri thức" if contributor
                else "Agent kỹ thuật (tự động)" if agent else "Quản trị tri thức — chủ hệ thống chỉ định")
        return IdentityContext(claims["sub"], "local:" + claims["sub"], ISSUER,
            roles, name,
            datetime.fromtimestamp(claims["iat"], UTC), datetime.fromtimestamp(claims["exp"], UTC),
            tenant_id=self.tenant, session_id=claims["jti"], is_synthetic=False, faculty_code="FIT")
