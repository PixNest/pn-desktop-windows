from __future__ import annotations

from fastapi import APIRouter

from app.state.client_tracker import list_clients, serialize_client

router = APIRouter(prefix="/clients", tags=["clients"])


@router.get("", summary="Recent clients")
async def recent_clients() -> dict[str, object]:
    clients = [serialize_client(c) for c in list_clients()]
    return {"clients": clients, "count": len(clients)}
