"""Inquiry-scoped collaboration, separate from operator credentials.

A route-local context carries the header through existing read/write helpers. It is
reset after every request and copied by Starlette into its worker thread.
"""
from contextvars import ContextVar
import hashlib
import secrets

from fastapi import Request
from fastapi.routing import APIRoute

contribution_key: ContextVar[str] = ContextVar('inquiry_contribution_key', default='')


class ResearchRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        async def scoped(request: Request):
            marker = contribution_key.set(request.headers.get('X-Inquiry-Contribution-Key', '')[:512])
            try:
                return await handler(request)
            finally:
                contribution_key.reset(marker)
        return scoped


def key_hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def can_contribute(meta: dict) -> bool:
    access = meta.get('contribution_access') or {}
    supplied = contribution_key.get()
    return bool(access.get('enabled') and supplied and secrets.compare_digest(key_hash(supplied), access.get('key_hash', '')))
