"""Shared-secret authentication for POST /review, the same as the detection service.

When ``REVIEW_API_KEY`` is set, ``POST /review`` needs a matching ``X-API-Key`` header. When it is unset (local
development and tests), no key is asked for. ``/health`` is always open for readiness probes.
"""

from __future__ import annotations

import hmac
import os

from fastapi import Header, HTTPException


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    expected = os.environ.get("REVIEW_API_KEY")
    if not expected:
        return
    if not x_api_key or not hmac.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
