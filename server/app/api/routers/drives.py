from __future__ import annotations
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_current_user, get_session
from app.models import User
from app.models.drive import DriveStatus, IndexedDrive
from app.models.photo import IndexedPhoto, PhotoIndexStatus
from app.schemas.intelligence import DriveCreate, DriveResponse
from app.utils.id import new_id

router = APIRouter(prefix="/drives", tags=["drives"])


def _drive_to_response(drive: IndexedDrive) -> DriveResponse:
    from pathlib import Path
    return DriveResponse(
        id=drive.id,
        label=drive.label,
        path=drive.path,
        status=drive.status.value,
        added_at=drive.added_at,
        last_indexed_at=drive.last_indexed_at,
        total_photos=drive.total_photos,
        indexed_photos=drive.indexed_photos,
        is_connected=Path(drive.path).exists(),
    )


@router.get("", response_model=list[DriveResponse])
async def list_drives(
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> list[DriveResponse]:
    result = await db.execute(select(IndexedDrive))
    drives = result.scalars().all()
    return [_drive_to_response(d) for d in drives]


@router.post("", response_model=DriveResponse, status_code=status.HTTP_201_CREATED)
async def add_drive(
    payload: DriveCreate,
    background_tasks: BackgroundTasks,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> DriveResponse:
    from pathlib import Path
    existing = await db.execute(select(IndexedDrive).where(IndexedDrive.path == payload.path))
    if existing.scalars().first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Drive path already added")
    drive = IndexedDrive(
        id=new_id(),
        label=payload.label,
        path=payload.path,
        status=DriveStatus.connected if Path(payload.path).exists() else DriveStatus.disconnected,
    )
    db.add(drive)
    await db.commit()
    await db.refresh(drive)
    # Trigger background indexing
    background_tasks.add_task(_trigger_drive_index, drive.id)
    return _drive_to_response(drive)


@router.delete("/{drive_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_drive(
    drive_id: str,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> None:
    drive = await db.get(IndexedDrive, drive_id)
    if not drive:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Drive not found")
    await db.delete(drive)
    await db.commit()


@router.post("/{drive_id}/index", status_code=status.HTTP_202_ACCEPTED)
async def trigger_reindex(
    drive_id: str,
    background_tasks: BackgroundTasks,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> dict:
    drive = await db.get(IndexedDrive, drive_id)
    if not drive:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Drive not found")
    background_tasks.add_task(_trigger_drive_index, drive_id)
    return {"status": "indexing_started", "drive_id": drive_id}


@router.get("/{drive_id}/status")
async def drive_status(
    drive_id: str,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> DriveResponse:
    drive = await db.get(IndexedDrive, drive_id)
    if not drive:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Drive not found")
    return _drive_to_response(drive)


async def _trigger_drive_index(drive_id: str) -> None:
    """Enqueue drive indexing task to background worker."""
    try:
        from app.services.background_worker import get_worker, TaskType
        worker = get_worker()
        if worker:
            await worker.enqueue(TaskType.drive_index, {"drive_id": drive_id})
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("Failed to enqueue drive index: %s", e)
