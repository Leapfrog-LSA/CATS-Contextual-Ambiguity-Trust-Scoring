import os

import pytest

os.environ.setdefault("CATS_API_KEY", "test-key")
os.environ.setdefault("CATS_API_KEY_PREV", "old-key")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("AUDIT_ENCRYPTION_KEY", "dGVzdGtleXRlc3RrZXl0ZXN0a2V5dGVzdGtleTAwMzI=")

from cats.core import security  # noqa: E402
from cats.core.config import settings  # noqa: E402
from cats.core.security import check_api_key_strength, resolve_tenant, verify_api_key, weak_api_keys  # noqa: E402


class TestVerifyApiKey:
    # Set the keys on settings directly: the CI environment pre-sets CATS_API_KEY,
    # so os.environ.setdefault above is a no-op there and settings already holds
    # the CI value. monkeypatch keeps each test isolated and self-restoring.
    def test_valid_current_key(self, monkeypatch):
        monkeypatch.setattr(settings, "cats_api_key", "test-key")
        assert verify_api_key("test-key") is True

    def test_valid_previous_key(self, monkeypatch):
        monkeypatch.setattr(settings, "cats_api_key", "current-key")
        monkeypatch.setattr(settings, "cats_api_key_prev", "old-key")
        assert verify_api_key("old-key") is True

    def test_invalid_key(self, monkeypatch):
        monkeypatch.setattr(settings, "cats_api_key", "test-key")
        monkeypatch.setattr(settings, "cats_api_key_prev", None)
        assert verify_api_key("wrong-key") is False

    def test_empty_key(self, monkeypatch):
        monkeypatch.setattr(settings, "cats_api_key", "test-key")
        monkeypatch.setattr(settings, "cats_api_key_prev", None)
        assert verify_api_key("") is False


class TestTenantResolution:
    def test_default_key_maps_to_default_tenant(self, monkeypatch):
        monkeypatch.setattr(settings, "cats_api_key", "primary")
        monkeypatch.setattr(settings, "cats_api_key_prev", None)
        monkeypatch.setattr(settings, "api_keys", None)
        assert verify_api_key("primary") is True
        assert resolve_tenant("primary") == "default"

    def test_mapped_keys_resolve_their_tenant(self, monkeypatch):
        monkeypatch.setattr(settings, "cats_api_key", "primary")
        monkeypatch.setattr(settings, "cats_api_key_prev", None)
        monkeypatch.setattr(settings, "api_keys", "keyA:tenantA, keyB:tenantB")
        assert verify_api_key("keyA") is True
        assert verify_api_key("keyB") is True
        assert resolve_tenant("keyA") == "tenantA"
        assert resolve_tenant("keyB") == "tenantB"
        # primary key still works and stays on the default tenant
        assert verify_api_key("primary") is True
        assert resolve_tenant("primary") == "default"
        # unknown key is rejected and has no tenant
        assert verify_api_key("nope") is False
        assert resolve_tenant("nope") == "default"

    def test_mapped_key_without_tenant_defaults(self, monkeypatch):
        monkeypatch.setattr(settings, "cats_api_key", "primary")
        monkeypatch.setattr(settings, "api_keys", "lonely")
        assert verify_api_key("lonely") is True
        assert resolve_tenant("lonely") == "default"


class TestRateLimitKeying:
    def test_bucket_is_per_api_key_and_hashed(self):
        from unittest.mock import Mock

        from cats.core.security import rate_limit_id

        req = Mock()
        bucket = rate_limit_id("secret-key", req)
        assert bucket.startswith("key:")
        assert "secret-key" not in bucket  # raw secrets never reach Redis keys
        assert bucket == rate_limit_id("secret-key", req)  # stable
        assert bucket != rate_limit_id("other-key", req)  # fair per key

    def test_falls_back_to_ip_without_key(self, monkeypatch):
        from unittest.mock import Mock

        from cats.core.security import rate_limit_id

        monkeypatch.setattr(settings, "trust_proxy_headers", True)
        req = Mock()
        req.headers = {"X-Forwarded-For": "1.2.3.4"}
        assert rate_limit_id("", req) == "ip:1.2.3.4"


class TestFailedAuthRateLimit:
    """Invalid API-key attempts are counted per client IP and get 429 over the
    limit. It is not a lockout: a correct key is still accepted (see
    APIKeyBearer)."""

    def _request(self, token="wrong-key", ip="9.9.9.9"):
        from unittest.mock import Mock

        req = Mock()
        req.headers = {"Authorization": f"Bearer {token}"}
        req.client.host = ip
        return req

    async def test_failed_attempts_hit_ip_bucket(self, monkeypatch):
        import cats.core.security as security

        monkeypatch.setattr(settings, "cats_api_key", "real-key")
        monkeypatch.setattr(settings, "cats_api_key_prev", None)
        monkeypatch.setattr(settings, "api_keys", None)
        monkeypatch.setattr(settings, "trust_proxy_headers", False)
        buckets = []

        async def fake_limit(client_id):
            buckets.append(client_id)
            return True

        monkeypatch.setattr(security, "check_rate_limit", fake_limit)
        import pytest
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc:
            await security.APIKeyBearer()(self._request())
        assert exc.value.status_code == 401
        assert buckets == ["authfail:9.9.9.9"]

    async def test_failed_attempts_over_limit_get_429(self, monkeypatch):
        import cats.core.security as security

        monkeypatch.setattr(settings, "cats_api_key", "real-key")
        monkeypatch.setattr(settings, "cats_api_key_prev", None)
        monkeypatch.setattr(settings, "api_keys", None)
        monkeypatch.setattr(settings, "trust_proxy_headers", False)

        async def exhausted(client_id):
            return False

        monkeypatch.setattr(security, "check_rate_limit", exhausted)
        import pytest
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc:
            await security.APIKeyBearer()(self._request())
        assert exc.value.status_code == 429


class TestNonAsciiApiKey:
    """hmac.compare_digest raises TypeError on non-ASCII str: such a key must be
    an ordinary failed attempt, not a 500 that skips the failed-auth limiter."""

    @pytest.fixture(autouse=True)
    def _keys(self, monkeypatch):
        monkeypatch.setattr(settings, "cats_api_key", "real-key")
        monkeypatch.setattr(settings, "cats_api_key_prev", "old-key")
        monkeypatch.setattr(settings, "api_keys", "keyA:tenantA")
        monkeypatch.setattr(settings, "trust_proxy_headers", False)

    def test_rejected_without_error(self):
        assert verify_api_key("\xe9") is False
        assert resolve_tenant("\xe9") == "default"

    @pytest.mark.parametrize("scheme", ["Bearer", "bearer"])
    @pytest.mark.parametrize("allowed, expected", [(True, 401), (False, 429)])
    async def test_counts_as_failed_attempt(self, monkeypatch, scheme, allowed, expected):
        from fastapi import HTTPException, Request

        buckets = []

        async def fake_limit(client_id):
            buckets.append(client_id)
            return allowed

        monkeypatch.setattr(security, "check_rate_limit", fake_limit)
        # A real Request, so the raw header bytes are decoded as in production.
        headers = [(b"authorization", scheme.encode() + b" \xe9")]
        request = Request({"type": "http", "headers": headers, "client": ("9.9.9.9", 1234)})

        with pytest.raises(HTTPException) as exc:
            await security.APIKeyBearer()(request)
        assert exc.value.status_code == expected
        assert buckets == ["authfail:9.9.9.9"]


class TestNginxForwardedForNotAppended:
    def test_nginx_overwrites_x_forwarded_for(self):
        """get_client_ip takes the FIRST X-Forwarded-For entry and it lands in
        the GDPR audit log, so nginx must overwrite the header with
        $remote_addr — $proxy_add_x_forwarded_for appends to a client-supplied
        value and would let callers forge the audited IP."""
        from pathlib import Path

        conf = Path(__file__).resolve().parents[2] / "deploy" / "nginx.conf"
        text = conf.read_text(encoding="utf-8")
        # Comments may mention the appending variable; active directives must not.
        directives = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
        assert not any("$proxy_add_x_forwarded_for" in ln for ln in directives)
        assert any("proxy_set_header X-Forwarded-For $remote_addr;" in ln for ln in directives)


class TestClientIpTrust:
    def _req(self, xff, host="10.0.0.9"):
        from unittest.mock import Mock

        req = Mock()
        req.headers = {"X-Forwarded-For": xff} if xff else {}
        req.client.host = host
        return req

    def test_xff_honoured_when_trusted(self, monkeypatch):
        from cats.core.security import get_client_ip

        monkeypatch.setattr(settings, "trust_proxy_headers", True)
        assert get_client_ip(self._req("1.2.3.4, 5.6.7.8")) == "1.2.3.4"

    def test_xff_ignored_when_untrusted(self, monkeypatch):
        from cats.core.security import get_client_ip

        monkeypatch.setattr(settings, "trust_proxy_headers", False)
        assert get_client_ip(self._req("1.2.3.4")) == "10.0.0.9"


class TestApiKeyStrength:
    """Threat model T7: short keys refuse start-up in production, warn elsewhere."""

    STRONG = "k" * 32

    def _keys(self, monkeypatch, current, prev=None, api_keys=None, env="production"):
        monkeypatch.setattr(settings, "cats_api_key", current)
        monkeypatch.setattr(settings, "cats_api_key_prev", prev)
        monkeypatch.setattr(settings, "api_keys", api_keys)
        monkeypatch.setattr(settings, "environment", env)

    def test_strong_keys_pass(self, monkeypatch):
        self._keys(monkeypatch, self.STRONG, prev=self.STRONG, api_keys=f"{self.STRONG}:acme")
        assert weak_api_keys() == []
        check_api_key_strength()  # does not raise

    def test_every_short_key_is_named_never_its_value(self, monkeypatch):
        self._keys(monkeypatch, "short-current", prev="short-prev", api_keys=f"tiny:acme,{self.STRONG}:big")
        weak = weak_api_keys()
        assert weak == ["CATS_API_KEY", "CATS_API_KEY_PREV", "CATS_API_KEYS (tenant acme)"]
        assert not any(secret in label for label in weak for secret in ("short-current", "short-prev", "tiny"))

    def test_boundary_is_32_characters(self, monkeypatch):
        self._keys(monkeypatch, "k" * 31)
        assert weak_api_keys() == ["CATS_API_KEY"]
        self._keys(monkeypatch, "k" * 32)
        assert weak_api_keys() == []

    def test_production_refuses_to_start(self, monkeypatch):
        self._keys(monkeypatch, "change-me-strong-random-key")  # the .env.example placeholder
        with pytest.raises(RuntimeError, match="CATS_API_KEY shorter than 32") as exc:
            check_api_key_strength()
        assert "change-me-strong-random-key" not in str(exc.value)

    def test_other_environments_only_warn(self, monkeypatch):
        warnings = []
        monkeypatch.setattr(security.logger, "warning", lambda event, **kw: warnings.append((event, kw)))
        self._keys(monkeypatch, "test-key", env="test")
        security.check_api_key_strength()  # does not raise
        assert warnings == [("api_key_weak", {"keys": ["CATS_API_KEY"], "min_length": 32, "env": "test"})]

    def test_production_refuses_non_ascii_keys(self, monkeypatch):
        secret = "è" + self.STRONG
        self._keys(monkeypatch, secret, prev=secret, api_keys=f"{secret}:acme,{self.STRONG}:big")
        with pytest.raises(RuntimeError) as exc:
            check_api_key_strength()
        message = str(exc.value)
        assert "CATS_API_KEY, CATS_API_KEY_PREV, CATS_API_KEYS (tenant acme) with non-ASCII" in message
        assert secret not in message
        assert "è" not in message

    def test_other_environments_only_warn_on_non_ascii_keys(self, monkeypatch):
        warnings = []
        monkeypatch.setattr(security.logger, "warning", lambda event, **kw: warnings.append((event, kw)))
        self._keys(monkeypatch, self.STRONG, api_keys=f"è{self.STRONG}:acme", env="test")
        security.check_api_key_strength()  # does not raise
        assert warnings == [("api_key_non_ascii", {"keys": ["CATS_API_KEYS (tenant acme)"], "env": "test"})]
