"""Small per-request HTTP helpers shared across endpoints/middleware."""
from __future__ import annotations

from fastapi import HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.user import User


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def get_clerk_id(request: Request) -> str | None:
    """
    Resolve the authenticated user's Clerk id, if any.

    Populated by JWTAuthMiddleware (CLR-031) from a verified session token.
    The X-Clerk-User-Id header is honoured ONLY when Clerk is not configured
    (CLERK_ISSUER empty: local dev and tests). With Clerk configured it is
    ignored — otherwise an anonymous request to an optional-auth endpoint
    (e.g. /api/v1/analyse) could claim any user's identity, quota and tier.
    Returns None for anonymous requests — callers must handle that case.
    """
    clerk_id: str | None = getattr(request.state, "clerk_id", None)
    if clerk_id:
        return clerk_id
    if get_settings().clerk_issuer:
        return None
    return request.headers.get("X-Clerk-User-Id")


def get_verified_clerk_id(request: Request) -> str | None:
    """Clerk id from a verified session token only (never a header)."""
    return getattr(request.state, "clerk_id", None) or None


async def require_user(request: Request, db: AsyncSession) -> User:
    """
    Resolve the authenticated User row for this request, or raise.

    401 if there's no Clerk id at all. A verified Clerk user with no row yet
    (first request after sign-up) is provisioned here; 503 if that fails.
    404 only for an unverified dev-header id with no row.
    """
    from app.services.users import get_or_create_user
    clerk_id = get_clerk_id(request)
    if not clerk_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required"
        )

    result = await db.execute(select(User).where(User.clerk_id == clerk_id))
    user = result.scalar_one_or_none()
    if user is None and get_verified_clerk_id(request) == clerk_id:
        user = await get_or_create_user(db, clerk_id)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Couldn't set up your account. Please try again shortly.",
            )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User record not found. Complete sign-up first.",
        )
    return user
