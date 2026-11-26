from __future__ import annotations

from datetime import datetime
from typing import Optional

from app.schemas.base import APIModel


class HostInfoResponse(APIModel):
    host_identifier: str
    host_name: str
    host_description: str
    api_name: str
    environment: str


class HostBindingRequest(APIModel):
    host_identifier: str
    host_address: Optional[str] = None


class HostBindingResponse(APIModel):
    host_identifier: Optional[str]
    bound: bool
    bound_at: Optional[datetime]
