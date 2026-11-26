from datetime import datetime

from pydantic import EmailStr, Field

from app.schemas.base import APIModel


class UserRegistrationRequest(APIModel):
    username: str = Field(min_length=3, max_length=50)
    email: EmailStr
    password: str = Field(min_length=8, max_length=100)
    display_name: str | None = Field(default=None, max_length=100)


class UserLoginRequest(APIModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=8, max_length=100)


class RefreshTokenRequest(APIModel):
    refresh_token: str


class AuthResponse(APIModel):
    user_id: str
    username: str
    display_name: str | None = None
    access_token: str
    refresh_token: str
    expires_at: datetime
