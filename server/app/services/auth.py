from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models import RefreshToken, User
from app.schemas import AuthResponse, RefreshTokenRequest, UserLoginRequest, UserRegistrationRequest
from app.schemas.profile import UserPreferences
from app.utils.time import utc_now

_settings = get_settings()


class AuthService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def register(self, payload: UserRegistrationRequest) -> AuthResponse:
        preferences = UserPreferences().model_dump()
        user = User(
            username=payload.username,
            email=payload.email,
            password_hash=hash_password(payload.password),
            display_name=payload.display_name,
            preferences=preferences,
        )

        self._session.add(user)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            raise ValueError("Username or email already exists") from exc

        response = await self._issue_tokens(user)
        await self._session.commit()
        return response

    async def login(self, payload: UserLoginRequest) -> AuthResponse:
        stmt = select(User).where(User.username == payload.username)
        result = await self._session.execute(stmt)
        user = result.scalars().first()
        if user is None or not verify_password(payload.password, user.password_hash):
            raise ValueError("Invalid username or password")
        if not user.is_active:
            raise ValueError("Account is deactivated")

        user.last_login_at = utc_now()
        await self._session.flush()

        response = await self._issue_tokens(user)
        await self._session.commit()
        return response

    async def refresh(self, payload: RefreshTokenRequest) -> AuthResponse:
        token_row = await self._get_refresh_token(payload.refresh_token)
        # Some SQLite drivers may return naive datetimes even when timezone=True was declared.
        # Normalize to UTC to avoid naive vs aware comparison errors.
        expires_at = token_row.expires_at
        if expires_at.tzinfo is None:  # pragma: no cover - depends on driver behavior
            from datetime import timezone

            expires_at = expires_at.replace(tzinfo=timezone.utc)
        now = utc_now()
        if token_row.revoked or expires_at < now:
            raise ValueError("Refresh token expired or revoked")

        claims = decode_token(payload.refresh_token)
        user_id = claims.get("sub")
        if user_id != token_row.user_id:
            raise ValueError("Refresh token invalid")

        user = await self._session.get(User, user_id)
        if user is None:
            raise ValueError("User no longer exists")

        response = await self._issue_tokens(user, replace_token=token_row)
        await self._session.commit()
        return response

    async def logout(self, payload: RefreshTokenRequest) -> None:
        token_row = await self._get_refresh_token(payload.refresh_token)
        token_row.revoked = True
        await self._session.flush()
        await self._session.commit()

    async def _issue_tokens(
        self,
        user: User,
        *,
        replace_token: RefreshToken | None = None,
    ) -> AuthResponse:
        access_token = create_access_token(user.id)
        refresh_token = create_refresh_token(user.id)
        access_expires_at = utc_now() + timedelta(
            minutes=_settings.jwt_access_token_expires_minutes
        )

        if replace_token is not None:
            replace_token.revoked = True

        refresh_entry = RefreshToken(
            token=refresh_token,
            user_id=user.id,
            expires_at=utc_now() + timedelta(days=_settings.jwt_refresh_token_expires_days),
        )
        self._session.add(refresh_entry)

        return AuthResponse(
            user_id=user.id,
            username=user.username,
            display_name=user.display_name,
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=access_expires_at,
        )

    async def _get_refresh_token(self, token: str) -> RefreshToken:
        stmt = select(RefreshToken).where(RefreshToken.token == token)
        result = await self._session.execute(stmt)
        token_row = result.scalars().first()
        if token_row is None:
            raise ValueError("Refresh token not found")
        return token_row
