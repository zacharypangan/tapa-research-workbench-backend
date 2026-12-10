"""Tests of Library, run and edition behaviour act as the owner; test_library_guard covers the guards."""
from fastapi import FastAPI

from app.api import library_guard


async def _allow() -> None:
    return None


def act_as_owner(app: FastAPI) -> None:
    app.dependency_overrides[library_guard.require_library_owner] = _allow
    app.dependency_overrides[library_guard.require_observation_writer] = _allow
    app.dependency_overrides[library_guard.require_owner] = _allow
