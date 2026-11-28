"""Security helpers: auth verification, filename sanitization, and security headers."""

from __future__ import annotations

import hmac
import re
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import get_settings

bearer_scheme = HTTPBearer(auto_error=False)


def sanitize_filename(filename: Optional[str]) -> str:
    """Strip path components and control chars to prevent path traversal and header injection."""
    raw = (filename or "unnamed_document").strip()
    # Strip both Unix and Windows separators
    raw = raw.replace("\\", "/").split("/")[-1]
    raw = re.sub(r"[\x00-\x1f\x7f<>:\"|?*]", "_", raw)
    raw = raw.lstrip(".")
    return (raw[:200] or "unnamed_document")


def verify_api_auth(
    request: Request,
    creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> str:
    """Enforce Bearer or X-API-Key token when API_AUTH_TOKEN is configured."""
    settings = get_settings()
    expected = settings.api_auth_token.strip()
    actor = request.headers.get("X-Actor-Id", "demo-reviewer").strip()[:120] or "demo-reviewer"

    if not expected:
        # Local/demo mode when no auth token is set
        return actor

    provided = creds.credentials if creds else request.headers.get("X-API-Key", "")
    if not provided or not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error_code": "UNAUTHORIZED", "message": "Valid API authentication credentials required."},
            headers={"WWW-Authenticate": "Bearer"},
        )
    return actor
