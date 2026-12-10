"""Owner-only changes on the hosted Workbench.

The hosted Workbench is open to read. Changing the Library (materials, files, extraction, keywords,
processing, translations, index builds) needs the same owner credential as inquiries: the
`X-Workbench-Admin-Token` header, compared with MODEL_GATEWAY_TOKEN. Searches, asks and reports use POST
but change nothing, so they stay open.

Graph research runs, turmeric editions, graph networks and the chat model proxy are owner-only as well
(`OWNER_ONLY`): they start model work, record review decisions or release results.

Source observations are the one exception. An invited contributor saves an observation on a source and then
adds it to their inquiry's Compare forms, so the observation routes also accept an enabled inquiry
contribution link: `X-Inquiry-Contribution-Key` together with `X-Inquiry-Workspace`, the inquiry it belongs to.
"""
from __future__ import annotations

import os
import secrets

from fastapi import Depends, Header, HTTPException

from app.inquiry.participation import key_hash


def owner_token_ok(token: str | None) -> bool:
    expected = os.getenv("MODEL_GATEWAY_TOKEN", "").strip()
    return bool(token) and len(expected) >= 32 and secrets.compare_digest(token.encode(), expected.encode())


def contribution_ok(key: str | None, workspace: str | None) -> bool:
    if not key or not workspace:
        return False
    from app.api.inquiries import get_store  # late import: the inquiry API imports the repository modules
    try:
        meta = get_store().get(workspace)
    except Exception:  # an unknown or malformed inquiry reference grants nothing
        return False
    access = meta.get("contribution_access") or {}
    return bool(access.get("enabled")) and secrets.compare_digest(key_hash(key), str(access.get("key_hash", "")))


async def require_library_owner(
    x_workbench_admin_token: str | None = Header(default=None, alias="X-Workbench-Admin-Token", max_length=512),
) -> None:
    if not owner_token_ok(x_workbench_admin_token):
        raise HTTPException(403, "Changing the Library requires the owner's sign-in")


async def require_owner(
    x_workbench_admin_token: str | None = Header(default=None, alias="X-Workbench-Admin-Token", max_length=512),
) -> None:
    if not owner_token_ok(x_workbench_admin_token):
        raise HTTPException(403, "This change requires the owner's sign-in")


async def require_observation_writer(
    x_workbench_admin_token: str | None = Header(default=None, alias="X-Workbench-Admin-Token", max_length=512),
    x_inquiry_contribution_key: str | None = Header(default=None, alias="X-Inquiry-Contribution-Key", max_length=512),
    x_inquiry_workspace: str | None = Header(default=None, alias="X-Inquiry-Workspace", max_length=200),
) -> None:
    if owner_token_ok(x_workbench_admin_token) or contribution_ok(x_inquiry_contribution_key, x_inquiry_workspace):
        return
    raise HTTPException(403, "Saving source observations requires the owner's sign-in or an inquiry contribution link")


LIBRARY_OWNER = [Depends(require_library_owner)]
OWNER_ONLY = [Depends(require_owner)]
OBSERVATION_WRITER = [Depends(require_observation_writer)]
