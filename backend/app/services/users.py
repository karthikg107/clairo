"""
Local User provisioning.

Clerk owns identity; our `users` table holds Clairo's per-user state (quota,
TOS acceptance, subscription). Nothing else creates that row, so it is made
on the first authenticated request, from the verified Clerk id plus the
user's primary email fetched from Clerk's Backend API.

Only ever called with a Clerk id taken from a VERIFIED session token
(request.state.clerk_id) — never from a client-supplied header.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.session import get_session_factory
from app.models.user import User
from app.services.clerk import fetch_primary_email

logger = get_logger(__name__)


async def _find(db: AsyncSession, clerk_id: str) -> User | None:
    result = await db.execute(select(User).where(User.clerk_id == clerk_id))
    return result.scalar_one_or_none()


async def get_or_create_user(db: AsyncSession, clerk_id: str) -> User | None:
    """
    Return the User row for this verified Clerk id, creating it if missing.
    Returns None if it can't be created (Clerk unreachable, no email, or the
    email already belongs to a different Clerk id).
    """
    user = await _find(db, clerk_id)
    if user is not None:
        return user

    email = await fetch_primary_email(clerk_id)
    if not email:
        logger.warning("user.provision_no_email")
        return None

    db.add(User(clerk_id=clerk_id, email=email))
    try:
        await db.commit()
    except IntegrityError:
        # Either a concurrent first request created it (fine — re-read), or
        # the email is taken by another Clerk account (can't provision).
        await db.rollback()
        user = await _find(db, clerk_id)
        if user is None:
            logger.warning("user.provision_conflict")
        return user

    user = await _find(db, clerk_id)
    logger.info("user.provisioned", user_id=str(user.id) if user else None)
    return user


async def ensure_user(clerk_id: str | None) -> None:
    """
    Best-effort provisioning for endpoints that don't otherwise hold a DB
    session (quota, analyse). Never raises: if it fails the request simply
    proceeds as it did before (anonymous-style quota).
    """
    if not clerk_id:
        return
    try:
        factory = get_session_factory()
        async with factory() as session:
            await get_or_create_user(session, clerk_id)
    except Exception as exc:
        logger.warning("user.ensure_failed", error=str(exc))
