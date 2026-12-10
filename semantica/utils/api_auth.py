"""
API-key authentication for Semantica's HTTP servers.

Lives outside ``semantica.explorer`` on purpose: ``semantica.server`` must be
able to protect its own routes (e.g. ``POST /build``) even when the Explorer
extras are not installed, so this module only depends on FastAPI.
``semantica.explorer.dependencies`` re-exports everything here.
"""

import hmac
import os

from fastapi import HTTPException, Security, status
from fastapi.security.api_key import APIKeyHeader

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def get_expected_api_key() -> str | None:
    """Read the configured API key from the environment on every call.

    Read fresh (not cached) so tests and ops tooling can rotate the key
    without restarting the process.
    """
    return os.environ.get("SEMANTICA_API_KEY") or None


def anonymous_access_allowed() -> bool:
    return os.environ.get("SEMANTICA_ALLOW_ANONYMOUS", "").strip().lower() == "true"


def is_valid_api_key(candidate: str | None) -> bool:
    """Return True if *candidate* matches the configured key, or if the
    server has explicitly opted into anonymous access."""
    if anonymous_access_allowed():
        return True
    expected = get_expected_api_key()
    if not expected:
        return False
    return bool(candidate) and hmac.compare_digest(candidate, expected)


def require_auth(api_key: str | None = Security(_api_key_header)) -> None:
    """Dependency enforcing the ``X-API-Key`` header on protected routes.

    Every API route except health/info/static assets should depend on this.
    If SEMANTICA_API_KEY is unset, requests are refused with 503 rather than
    silently served unauthenticated — SEMANTICA_ALLOW_ANONYMOUS=true opts
    into that explicitly for local development.
    """
    if anonymous_access_allowed():
        return
    expected = get_expected_api_key()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Server is not configured for authentication. Set the "
                "SEMANTICA_API_KEY environment variable, or explicitly opt "
                "into unauthenticated access (development only) with "
                "SEMANTICA_ALLOW_ANONYMOUS=true."
            ),
        )
    if not api_key or not hmac.compare_digest(api_key, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key. Send it as the X-API-Key header.",
        )
