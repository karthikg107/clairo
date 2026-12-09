"""
User provisioning on first sign-in, and the X-Clerk-User-Id header being
ignored once Clerk is configured.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.core import http as http_module
from app.core.http import get_clerk_id, get_verified_clerk_id, require_user
from app.models.user import User
from app.services import clerk as clerk_module
from app.services import users as users_module
from app.services.users import ensure_user, get_or_create_user


def _request(state_clerk_id: str | None = None, header: str | None = None):
    headers = {"X-Clerk-User-Id": header} if header else {}
    return SimpleNamespace(state=SimpleNamespace(clerk_id=state_clerk_id), headers=headers)


def _settings(issuer: str):
    return SimpleNamespace(clerk_issuer=issuer)


def _db(*rows):
    """AsyncSession mock whose successive execute() calls return `rows`."""
    db = MagicMock()
    results = []
    for row in rows:
        r = MagicMock()
        r.scalar_one_or_none.return_value = row
        results.append(r)
    db.execute = AsyncMock(side_effect=results)
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    db.add = MagicMock()
    return db


# ── header handling ────────────────────────────────────────────────────────


def test_header_used_when_clerk_not_configured():
    with patch.object(http_module, "get_settings", return_value=_settings("")):
        assert get_clerk_id(_request(header="user_dev")) == "user_dev"


def test_header_ignored_when_clerk_configured():
    with patch.object(http_module, "get_settings", return_value=_settings("https://x.clerk.accounts.dev")):
        assert get_clerk_id(_request(header="user_victim")) is None


def test_verified_id_wins_over_header():
    with patch.object(http_module, "get_settings", return_value=_settings("https://x.clerk.accounts.dev")):
        assert get_clerk_id(_request("user_real", header="user_victim")) == "user_real"


def test_verified_clerk_id_never_reads_header():
    assert get_verified_clerk_id(_request(header="user_victim")) is None
    assert get_verified_clerk_id(_request("user_real")) == "user_real"


# ── Clerk email lookup ─────────────────────────────────────────────────────


def _fake_client(status: int, payload: dict):
    resp = MagicMock(status_code=status)
    resp.json.return_value = payload
    client = MagicMock()
    client.get = AsyncMock(return_value=resp)
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=client)
    ctx.__aexit__ = AsyncMock(return_value=False)
    return MagicMock(return_value=ctx)


@pytest.mark.asyncio
async def test_fetch_primary_email_picks_primary():
    payload = {
        "primary_email_address_id": "e2",
        "email_addresses": [
            {"id": "e1", "email_address": "old@example.com"},
            {"id": "e2", "email_address": "main@example.com"},
        ],
    }
    with patch.object(clerk_module, "get_secret", return_value={"secret_key": "sk_test_x"}), \
         patch.object(clerk_module.httpx, "AsyncClient", _fake_client(200, payload)):
        assert await clerk_module.fetch_primary_email("user_1") == "main@example.com"


@pytest.mark.asyncio
async def test_fetch_primary_email_none_on_error_status():
    with patch.object(clerk_module, "get_secret", return_value={"secret_key": "sk_test_x"}), \
         patch.object(clerk_module.httpx, "AsyncClient", _fake_client(404, {})):
        assert await clerk_module.fetch_primary_email("user_1") is None


@pytest.mark.asyncio
async def test_fetch_primary_email_none_without_secret():
    with patch.object(clerk_module, "get_secret", return_value={"secret_key": ""}):
        assert await clerk_module.fetch_primary_email("user_1") is None


# ── get_or_create_user ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_existing_user_returned_without_clerk_call():
    user = User(clerk_id="user_1", email="a@example.com")
    fetch = AsyncMock()
    with patch.object(users_module, "fetch_primary_email", fetch):
        assert await get_or_create_user(_db(user), "user_1") is user
    fetch.assert_not_called()


@pytest.mark.asyncio
async def test_missing_user_is_created_from_clerk_email():
    created = User(clerk_id="user_1", email="a@example.com")
    db = _db(None, created)
    with patch.object(users_module, "fetch_primary_email", AsyncMock(return_value="a@example.com")):
        assert await get_or_create_user(db, "user_1") is created
    added = db.add.call_args.args[0]
    assert (added.clerk_id, added.email) == ("user_1", "a@example.com")
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_no_email_means_no_row():
    db = _db(None)
    with patch.object(users_module, "fetch_primary_email", AsyncMock(return_value=None)):
        assert await get_or_create_user(db, "user_1") is None
    db.add.assert_not_called()


@pytest.mark.asyncio
async def test_concurrent_create_rereads_existing_row():
    winner = User(clerk_id="user_1", email="a@example.com")
    db = _db(None, winner)
    db.commit = AsyncMock(side_effect=IntegrityError("insert", {}, Exception("dup")))
    with patch.object(users_module, "fetch_primary_email", AsyncMock(return_value="a@example.com")):
        assert await get_or_create_user(db, "user_1") is winner
    db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_email_taken_by_other_account_returns_none():
    db = _db(None, None)
    db.commit = AsyncMock(side_effect=IntegrityError("insert", {}, Exception("dup email")))
    with patch.object(users_module, "fetch_primary_email", AsyncMock(return_value="a@example.com")):
        assert await get_or_create_user(db, "user_1") is None


# ── require_user ───────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_require_user_provisions_verified_user():
    created = User(clerk_id="user_1", email="a@example.com")
    with patch.object(users_module, "get_or_create_user", AsyncMock(return_value=created)):
        assert await require_user(_request("user_1"), _db(None)) is created


@pytest.mark.asyncio
async def test_require_user_503_when_provisioning_fails():
    with patch.object(users_module, "get_or_create_user", AsyncMock(return_value=None)), \
         pytest.raises(HTTPException) as exc:
        await require_user(_request("user_1"), _db(None))
    assert exc.value.status_code == 503


@pytest.mark.asyncio
async def test_require_user_never_provisions_header_identity():
    provision = AsyncMock()
    with patch.object(http_module, "get_settings", return_value=_settings("")), \
         patch.object(users_module, "get_or_create_user", provision), \
         pytest.raises(HTTPException) as exc:
        await require_user(_request(header="user_dev"), _db(None))
    assert exc.value.status_code == 404
    provision.assert_not_called()


# ── ensure_user ────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_ensure_user_noop_for_anonymous():
    with patch.object(users_module, "get_session_factory") as factory:
        await ensure_user(None)
    factory.assert_not_called()


@pytest.mark.asyncio
async def test_ensure_user_swallows_errors():
    with patch.object(users_module, "get_session_factory", side_effect=RuntimeError("db down")):
        await ensure_user("user_1")  # must not raise
