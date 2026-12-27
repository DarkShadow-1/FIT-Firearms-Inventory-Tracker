"""Test client that sends the session's CSRF token on every post, like fit.js does
(the token checks themselves are tested in release_240_test.py with the plain client)."""
from fastapi.testclient import TestClient as _TestClient


class TestClient(_TestClient):
    def request(self, method, url, **kw):
        if method.upper() not in ("GET", "HEAD", "OPTIONS"):
            tok = self.cookies.get("fit_csrf")
            if not tok:
                super().request("GET", "/healthz")
                tok = self.cookies.get("fit_csrf")
            headers = dict(kw.pop("headers", None) or {})
            headers.setdefault("X-CSRF-Token", tok or "")
            kw["headers"] = headers
        return super().request(method, url, **kw)
