from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, verify_password
from app.models import User
from app.schemas.profile import (
    PasswordChangeRequest,
    UserPreferences,
    UserPreferencesUpdateRequest,
    UserProfileUpdateRequest,
)
from app.utils.pydantic import model_to_dict
from app.utils.time import utc_now


class ProfileService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def update_profile(self, user: User, payload: UserProfileUpdateRequest) -> User:
        if payload.email and payload.email != user.email:
            await self._ensure_unique_email(user.id, payload.email)
            user.email = payload.email
        if payload.display_name is not None:
            user.display_name = payload.display_name
        await self._session.flush()
        await self._session.commit()
        return user

    async def update_preferences(
        self, user: User, payload: UserPreferencesUpdateRequest
    ) -> UserPreferences:
        preferences = model_to_dict(payload.preferences)
        merged = {**(user.preferences or {}), **preferences}
        user.preferences = merged
        await self._session.flush()
        await self._session.commit()
        return UserPreferences(**merged)

    async def change_password(self, user: User, payload: PasswordChangeRequest) -> None:
        if not verify_password(payload.current_password, user.password_hash):
            raise ValueError("Current password is incorrect")
        user.password_hash = hash_password(payload.new_password)
        user.last_login_at = utc_now()
        await self._session.flush()
        await self._session.commit()

    async def _ensure_unique_email(self, user_id: str, email: str) -> None:
        stmt = select(User.id).where(User.email == email, User.id != user_id)
        result = await self._session.execute(stmt)
        if result.scalar() is not None:
            raise ValueError("Email already in use")
