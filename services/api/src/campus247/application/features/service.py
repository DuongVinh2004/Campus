"""Feature service (F0.3): resolves the effective value of every feature and runs the preview -> confirm change flow.

Priority (highest first): emergency off, unexpired admin override matching the audience, legacy environment variable,
profile file, registry default. Dependencies, startup wiring and system capabilities then narrow the result.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from campus247.features.registry import BY_KEY, FEATURES, FeatureDefinition, feature_for_path, validate_registry
from campus247.ports.campus_ops import OpsError, uuid7
from campus247.ports.identity import IdentityContext, IdentityRole

ADMIN_ROLES = {IdentityRole.SYSTEM_ADMIN, IdentityRole.KNOWLEDGE_ADMIN}
AUDIENCE_ROLES = {role.value for role in IdentityRole} | {"GUEST"}
MAX_SUBJECTS = 200
CACHE_SECONDS = 2.0
PREVIEW_TTL = timedelta(minutes=10)
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
TRUE_WORDS, FALSE_WORDS = {"1", "true", "on", "yes"}, {"0", "false", "off", "no", ""}


def parse_bool(raw: Any) -> bool | None:
    if isinstance(raw, bool):
        return raw
    word = str(raw).strip().lower()
    return True if word in TRUE_WORDS else False if word in FALSE_WORDS else None


@dataclass(frozen=True)
class FeatureExplanation:
    key: str
    enabled: bool
    reasons: tuple[str, ...]
    source: str


def _audience(raw: Any) -> dict:
    """The people a change is for, checked in full: it is read on every request, and a rule nobody can match or a value of
    the wrong shape would switch the feature off (or break the lookup) for everyone."""
    if not isinstance(raw, dict) or set(raw) - {"roles", "subjects", "percent"}:
        raise OpsError(422, "FEATURE_VALUE_INVALID", "Đối tượng không hợp lệ.")
    out: dict[str, Any] = {}
    for key, allowed in (("roles", AUDIENCE_ROLES), ("subjects", None)):
        values = raw.get(key)
        if values is None:
            continue
        if (not isinstance(values, list) or not values or len(values) > MAX_SUBJECTS or any(not isinstance(v, str) or not v.strip() for v in values)
                or (allowed is not None and set(values) - allowed)):
            raise OpsError(422, "FEATURE_VALUE_INVALID", "Vai trò không hợp lệ." if allowed else f"Danh sách người dùng phải có từ 1 đến {MAX_SUBJECTS} mã.")
        out[key] = sorted(set(values))
    percent = raw.get("percent")
    if percent is not None:
        if isinstance(percent, bool) or not isinstance(percent, int) or not 0 <= percent <= 100:
            raise OpsError(422, "FEATURE_VALUE_INVALID", "Tỷ lệ phải là số nguyên 0-100.")
        out["percent"] = percent
    return out


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


class FeatureService:
    def __init__(self, *, store=None, profile_values: dict[str, Any] | None = None, env: dict[str, str] | None = None,
                 capabilities: Callable[[], dict[str, bool]] | None = None, wired: frozenset[str] | None = None,
                 clock: Callable[[], datetime] | None = None, monotonic: Callable[[], float] = time.monotonic,
                 signing_key: str = "feature-flags-local", profile: str = "local", features=FEATURES):
        problems = validate_registry(features)
        if problems:
            raise ValueError("feature registry invalid: " + "; ".join(problems))
        self.features = {f.key: f for f in features}
        self.store, self.profile, self._key = store, profile, signing_key.encode()
        self.env = dict(env or {})
        self.profile_values = dict(profile_values or {})
        unknown = sorted(set(self.profile_values) - set(self.features))
        if unknown:
            raise ValueError("unknown feature key in profile file: " + ", ".join(unknown))
        off = {x.strip() for x in self.env.get("CAMPUS247_FEATURES_OFF", "").split(",") if x.strip()}
        self.emergency_all, self.emergency = "*" in off, off - {"*"}
        self.capabilities = capabilities
        self.wired = wired  # None = every startup_wired feature counts as wired
        self.clock, self._mono = clock or (lambda: datetime.now(timezone.utc)), monotonic
        self._cache: tuple[int, dict[str, dict]] = (0, {})
        self._cache_at = -1e9
        self.store_error = False
        self.names: Callable[[IdentityContext], dict[str, str]] = lambda actor: {}  # subject id -> name, for the history of changes
        # dependents for the admin view
        self.dependents: dict[str, list[str]] = {k: [] for k in self.features}
        for f in features:
            for dep in f.depends_on:
                self.dependents[dep].append(f.key)

    # ------------------------------------------------------------ overrides cache
    def _overrides(self) -> tuple[int, dict[str, dict]]:
        if self.store is None:
            return 0, {}
        now = self._mono()
        if now - self._cache_at < CACHE_SECONDS:
            return self._cache
        try:
            version = self.store.version()
            if version != self._cache[0] or self._cache_at < 0:
                self._cache = self.store.overrides()
            self.store_error = False
        except Exception:  # noqa: BLE001 -- keep the last good snapshot, report through store_error
            self.store_error = True
        self._cache_at = now
        return self._cache

    def version(self) -> int:
        return self._overrides()[0]

    # ------------------------------------------------------------ resolution
    @staticmethod
    def _percent(key: str, subject: str) -> int:
        return int(hashlib.sha256(f"{key}:{subject}".encode()).hexdigest()[:8], 16) % 100

    def _audience_ok(self, f: FeatureDefinition, audience: dict, actor: IdentityContext | None) -> bool:
        if not audience:
            return True
        if f.kind in {"job", "ops"}:
            return True
        roles = set(audience.get("roles") or [])
        if roles:
            have = {r.value for r in actor.roles} if actor else {"GUEST"}
            if not roles & have:
                return False
        subjects = audience.get("subjects")
        if subjects and (actor is None or actor.subject_id not in subjects):
            return False
        percent = audience.get("percent")
        if percent is not None and (actor is None or self._percent(f.key, actor.subject_id) >= int(percent)):
            return False
        return True

    def _expired(self, override: dict) -> bool:
        return bool(override["expires_at"]) and override["expires_at"] <= _iso(self.clock())

    def _configured(self, f: FeatureDefinition, actor: IdentityContext | None, overrides: dict[str, dict]) -> tuple[Any, str, bool]:
        """(value, source, audience_excluded)."""
        if f.locked:
            return True, "locked", False
        if self.emergency_all or f.key in self.emergency:
            return False, "emergency_off", False
        ov = overrides.get(f.key)
        excluded = False
        if ov and not self._expired(ov):
            if self._audience_ok(f, ov["audience"], actor):
                return self._coerce(f, ov["value"]), "override", False
            excluded = True
        if f.env_alias and f.env_alias in self.env:
            parsed = self._env_value(f, self.env[f.env_alias])
            if parsed is not None:
                return parsed, "env", excluded
        if f.key in self.profile_values:
            return self._coerce(f, self.profile_values[f.key]), "profile", excluded
        return self._default(f), "default", excluded

    @staticmethod
    def _default(f: FeatureDefinition) -> Any:
        return f.default_value if f.variants else f.default

    @staticmethod
    def _coerce(f: FeatureDefinition, raw: Any) -> Any:
        if f.variants:
            word = str(raw).strip().lower()
            return word if word in f.variants else f.default_value
        parsed = parse_bool(raw)
        return f.default if parsed is None else parsed

    @staticmethod
    def _env_value(f: FeatureDefinition, raw: str) -> Any:
        if f.variants:
            word = raw.strip().lower()
            return word if word in f.variants else None
        if f.key in {"identity.oidc"}:
            return bool(raw.strip())
        return parse_bool(raw)

    def explain(self, key: str, actor: IdentityContext | None = None, *, _overrides=None, _depth=0) -> FeatureExplanation:
        f = self.features[key]
        overrides = _overrides if _overrides is not None else self._overrides()[1]
        value, source, excluded = self._configured(f, actor, overrides)
        reasons: list[str] = []
        configured_on = (value != f.variants[0]) if f.variants else bool(value)
        if not configured_on:
            reasons.append("EMERGENCY_OFF" if source == "emergency_off" else "AUDIENCE_EXCLUDED" if excluded else "CONFIGURED_OFF")
        elif not f.locked:
            for dep in f.depends_on:
                if _depth < 12 and not self.explain(dep, actor, _overrides=overrides, _depth=_depth + 1).enabled:
                    reasons.append(f"DEPENDENCY_OFF:{dep}")
            if f.startup_wired and self.wired is not None and key not in self.wired:
                reasons.append("NOT_WIRED_RESTART_REQUIRED")
            if f.capability and f.capability_scope == "all" and self.capabilities is not None and self.capabilities().get(f.capability) is False:
                reasons.append("SYSTEM_STATE:" + f.capability)
        enabled = not reasons
        return FeatureExplanation(key, enabled, tuple(reasons), source)

    def wire_at_startup(self, key: str, wire) -> bool:
        """Start a startup_wired feature that is configured on: call ``wire()`` and count the feature as wired. A feature
        configured off is not wired, so switching it on later says "restart required" instead of serving half-built
        routes (for example tables that were never created). Returns whether it was wired."""
        explanation = self.explain(key)
        if not explanation.enabled and set(explanation.reasons) != {"NOT_WIRED_RESTART_REQUIRED"}:
            return False
        wire()
        if self.wired is not None:
            self.wired = frozenset(self.wired | {key})
        return True

    def enabled(self, key: str, actor: IdentityContext | None = None) -> bool:
        if key not in self.features:
            raise KeyError(key)
        return self.explain(key, actor).enabled

    def value(self, key: str, actor: IdentityContext | None = None) -> Any:
        f = self.features[key]
        if not f.variants:
            return self.enabled(key, actor)
        exp = self.explain(key, actor)
        if not exp.enabled:
            return f.variants[0]
        return self._configured(f, actor, self._overrides()[1])[0]

    def snapshot(self, actor: IdentityContext | None = None, *, client_only: bool = False) -> dict[str, Any]:
        version, overrides = self._overrides()
        values = {}
        for k, f in self.features.items():
            if client_only and not f.client_visible:
                continue
            if f.variants:
                exp = self.explain(k, actor, _overrides=overrides)
                values[k] = self._configured(f, actor, overrides)[0] if exp.enabled else f.variants[0]
            else:
                values[k] = self.explain(k, actor, _overrides=overrides).enabled
        return {"version": version, "features": values}

    def feature_for_path(self, path: str, method: str = "GET") -> str | None:
        key = feature_for_path(path)
        if key is None:
            return None
        f = self.features[key]
        if f.capability_scope == "write" and f.capability and method.upper() not in WRITE_METHODS:
            return key  # reads still gated by the config; only the capability part is write-only (handled in explain)
        return key

    def gate(self, path: str, method: str, actor: IdentityContext | None) -> str | None:
        """Key of the disabled feature that owns this request, or None when the request may proceed."""
        key = feature_for_path(path)
        if key is None:
            return None
        f = self.features[key]
        exp = self.explain(key, actor)
        if exp.enabled:
            if f.capability and f.capability_scope == "write" and method.upper() in WRITE_METHODS and self.capabilities is not None:
                if self.capabilities().get(f.capability) is False:
                    return key
            return None
        # capability reasons never block reads
        return key

    def tool_enabled(self, tool_id: str, actor: IdentityContext | None = None) -> bool:
        owner = next((f.key for f in self.features.values() if tool_id in f.tools), None)
        return True if owner is None else self.enabled(owner, actor)

    # The old exam and exit-ticket reminders stop when their replacement is on, so nobody is nudged twice.
    SUPERSEDED_BY = {"exam_reminders": "proactive.nudges", "exit_ticket_reminders": "proactive.nudges"}

    def job_enabled(self, job: str) -> bool:
        owner = next((f.key for f in self.features.values() if job in f.jobs), None)
        if job in self.SUPERSEDED_BY and self.enabled(self.SUPERSEDED_BY[job]):
            return False
        return True if owner is None else self.enabled(owner)

    # ------------------------------------------------------------ admin view
    def admin_items(self) -> dict[str, Any]:
        version, overrides = self._overrides()
        items = []
        for f in self.features.values():
            value, source, _ = self._configured(f, None, overrides)
            exp = self.explain(f.key, None, _overrides=overrides)
            ov = overrides.get(f.key)
            # A change for some people only does not show in the value above, which is what everybody else gets.
            limited = ov is not None and source != "override" and not self._expired(ov) and source != "emergency_off"
            sources = {"default": self._default(f), "profile": self.profile_values.get(f.key),
                       "env": self.env.get(f.env_alias) if f.env_alias else None, "override": ov["value"] if ov else None,
                       "emergency_off": f.key in self.emergency or self.emergency_all}
            items.append({
                "key": f.key, "title": f.title, "area": f.area, "kind": f.kind, "locked": f.locked, "startup_wired": f.startup_wired,
                "variants": list(f.variants), "depends_on": list(f.depends_on), "dependents": self.dependents[f.key],
                "configured": {"value": value, "source": source, **({"expires_at": ov["expires_at"], "reason": ov["reason"], "by": ov["by"], "at": ov["at"],
                                                                      "audience": ov["audience"]} if ov and source == "override" else {})},
                "limited": {"value": self._coerce(f, ov["value"]), **{k: ov[k] for k in ("audience", "expires_at", "reason", "by", "at")}} if limited else None,
                "sources": sources, "effective_for_all": exp.enabled, "off_reasons": list(exp.reasons),
                "entry_points": {"api": list(f.api_prefixes) + list(f.api_patterns), "pages": list(f.pages), "jobs": list(f.jobs), "tools": list(f.tools)},
                "cost": f.cost, "limitation": f.limitation})
        return {"version": version, "profile": self.profile, "store_error": self.store_error, "items": items}

    def summary(self) -> dict[str, Any]:
        """Counts for the operations page: features off, admin overrides in force, features waiting for a restart, and the
        overrides that end within 24 hours (when they end the feature silently returns to its configured default)."""
        data = self.admin_items()
        items = data["items"]
        horizon = _iso(self.clock() + timedelta(hours=24))
        changed = [(i["key"], i["configured"] if i["configured"]["source"] == "override" else i["limited"]) for i in items]
        changed = [(key, change) for key, change in changed if change]
        ending = sorted((change["expires_at"], key) for key, change in changed if change.get("expires_at") and change["expires_at"] <= horizon)
        return {"off": sum(1 for i in items if not i["effective_for_all"]), "overrides": len(changed),
                "restart_required": sum(1 for i in items if "NOT_WIRED_RESTART_REQUIRED" in i["off_reasons"]), "store_error": data["store_error"],
                "expiring_soon": [{"key": key, "expires_at": at} for at, key in ending]}

    # ------------------------------------------------------------ change flow
    @staticmethod
    def require_admin(actor: IdentityContext) -> None:
        if not ADMIN_ROLES.intersection(actor.roles):
            raise OpsError(403, "FORBIDDEN", "Chỉ quản trị viên mới đổi được cờ tính năng.")

    def _token(self, preview_id: str, actor: str, payload_hash: str) -> str:
        return hmac.new(self._key, f"{preview_id}|{actor}|{payload_hash}".encode(), hashlib.sha256).hexdigest()

    def preview_change(self, actor: IdentityContext, key: str, *, value: Any = None, audience: dict | None = None,
                       expires_at: str | None = None, reason: str = "", expected_version: int, remove: bool = False) -> dict:
        self.require_admin(actor)
        f = self.features.get(key)
        if f is None:
            raise OpsError(404, "FEATURE_UNKNOWN", "Không có tính năng này.")
        if f.locked:
            raise OpsError(422, "FEATURE_LOCKED", "Tính năng lõi không được tắt.")
        reason = (reason or "").strip()
        if len(reason) < 10 or len(reason) > 300:
            raise OpsError(422, "FEATURE_VALUE_INVALID", "Lý do phải từ 10 đến 300 ký tự.")
        audience = _audience(audience or {})
        if audience and f.kind in {"job", "ops"}:
            raise OpsError(422, "FEATURE_VALUE_INVALID", "Việc nền không áp dụng theo đối tượng.")
        if not remove:
            if f.variants:
                value = str(value).lower()
                if value not in f.variants:
                    raise OpsError(422, "FEATURE_VALUE_INVALID", "Giá trị ngoài danh sách cho phép.")
            else:
                if not isinstance(value, bool):
                    raise OpsError(422, "FEATURE_VALUE_INVALID", "Giá trị phải là bật hoặc tắt.")
            if expires_at:
                try:
                    exp = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
                    if exp.tzinfo is None:
                        exp = exp.replace(tzinfo=timezone.utc)
                except ValueError:
                    raise OpsError(422, "FEATURE_VALUE_INVALID", "Hạn không hợp lệ.") from None
                if exp <= self.clock():
                    raise OpsError(422, "FEATURE_VALUE_INVALID", "Hạn đã qua.")
                expires_at = _iso(exp)
            turning_on = value is True or (f.variants and value != f.variants[0])
            if turning_on:
                for dep in f.depends_on:
                    if not self.enabled(dep):
                        raise OpsError(409, "FEATURE_DEPENDENCY_OFF", f"Cần bật '{dep}' trước.")
        version = self.version()
        if expected_version != version:
            raise OpsError(409, "FEATURE_VERSION_CONFLICT", f"Phiên bản cờ đã đổi (hiện tại {version}).")
        overrides = self._overrides()[1]
        if remove and key not in overrides:
            raise OpsError(409, "FEATURE_NOT_CHANGED", "Tính năng này đang theo cấu hình, không có thay đổi nào để bỏ.")
        payload = {"key": key, "value": None if remove else value, "audience": {} if remove else audience,
                   "expires_at": None if remove else expires_at, "reason": reason, "remove": bool(remove)}
        payload_hash = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        preview_id = uuid7()
        expires = self.clock() + PREVIEW_TTL
        self.store.save_preview(preview_id, actor.subject_id, payload, payload_hash, version, _iso(expires))
        current = self.explain(key).enabled if not f.variants else self.value(key)
        # Taking a change back gives the configured value again, which may just as well switch things off.
        becomes = self._configured(f, None, {k: v for k, v in overrides.items() if k != key})[0] if remove else value
        to_off = becomes is False or (bool(f.variants) and becomes == f.variants[0])
        impact = {"also_off": self._cascade(key) if to_off else [], "api_prefixes": list(f.api_prefixes), "pages": list(f.pages),
                  "jobs": list(f.jobs), "data_kept": True,
                  "restart_required": bool(f.startup_wired and becomes is True and self.wired is not None and key not in self.wired),
                  "limitation": f.limitation}
        return {"preview_id": preview_id, "confirmation_token": self._token(preview_id, actor.subject_id, payload_hash), "expires_at": _iso(expires),
                "change": {"key": key, "from": current, "to": None if remove else value, "becomes": becomes, "remove": bool(remove)}, "impact": impact}

    def _cascade(self, key: str) -> list[str]:
        out, stack = [], list(self.dependents[key])
        while stack:
            k = stack.pop()
            if k not in out:
                out.append(k)
                stack.extend(self.dependents[k])
        return sorted(k for k in out if self.enabled(k))

    def confirm_change(self, actor: IdentityContext, preview_id: str, token: str, idempotency_key: str) -> dict:
        self.require_admin(actor)
        if not idempotency_key or len(idempotency_key) > 200:
            raise OpsError(422, "IDEMPOTENCY_KEY_REQUIRED", "Thiếu Idempotency-Key.")
        if not token:
            raise OpsError(428, "CONFIRMATION_REQUIRED", "Cần xác nhận.")
        try:
            receipt = self.store.apply(preview_id=preview_id, actor=actor.subject_id, idempotency_key=idempotency_key, now=_iso(self.clock()),
                                       token_check=lambda payload_hash: hmac.compare_digest(self._token(preview_id, actor.subject_id, payload_hash), token))
        except KeyError:
            raise OpsError(410, "PREVIEW_EXPIRED", "Bản xem trước đã hết hạn hoặc đã dùng.") from None
        except PermissionError:
            raise OpsError(428, "CONFIRMATION_REQUIRED", "Mã xác nhận không đúng.") from None
        except ValueError as error:
            if str(error) == "IDEMPOTENCY_KEY_REUSED":
                raise OpsError(409, "IDEMPOTENCY_KEY_REUSED", "Khóa này đã dùng cho một thay đổi khác.") from None
            raise OpsError(409, "FEATURE_VERSION_CONFLICT", "Phiên bản cờ đã đổi: " + str(error).split(":")[-1]) from None
        self._cache_at = -1e9  # this process sees its own change immediately
        return receipt

    def audit(self, actor: IdentityContext, key: str | None, cursor: int | None, limit: int = 50) -> dict:
        self.require_admin(actor)
        limit = max(1, min(limit, 200))
        rows = self.store.audit(key, cursor, limit + 1)
        more, rows = len(rows) > limit, rows[:limit]
        names = self.names(actor) if rows else {}
        return {"items": [{**r, "by_name": names.get(r["by"])} for r in rows], "next_cursor": rows[-1]["id"] if more else None}
