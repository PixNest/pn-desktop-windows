from __future__ import annotations
from datetime import datetime
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_current_user, get_session
from app.models import MediaItem, User
from app.models.drive import IndexedDrive
from app.models.photo import IndexedPhoto
from app.schemas.intelligence import (
    AlbumItem,
    AlbumsResponse,
    SearchRequest,
    SearchResponse,
    TimelineGroup,
    TimelinePhotoItem,
    TimelineResponse,
    WorkerStatusResponse,
)

router = APIRouter(prefix="/intelligence", tags=["intelligence"])


@router.get("/status", response_model=WorkerStatusResponse)
async def get_worker_status(_: User = Depends(get_current_user)) -> WorkerStatusResponse:
    from app.services import background_worker, face_engine
    worker = background_worker.get_worker()
    status = worker.get_status() if worker else background_worker.WorkerStatus()
    return WorkerStatusResponse(
        total_queued=status.total_queued,
        total_processed=status.total_processed,
        currently_processing=status.currently_processing,
        current_task_type=status.current_task_type,
        is_running=status.is_running,
        errors=status.errors,
        face_recognition_available=face_engine.is_available(),
    )


@router.get("/timeline", response_model=TimelineResponse)
async def get_timeline(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> TimelineResponse:
    # Fetch uploaded media items
    media_result = await db.execute(
        select(MediaItem)
        .where(
            MediaItem.user_id == current_user.id,
            MediaItem.status == "completed",
        )
        .order_by(MediaItem.original_date.desc().nullslast(), MediaItem.created_date.desc())
        .limit(500)
    )
    media_items = media_result.scalars().all()

    # Fetch indexed drives
    drive_result = await db.execute(select(IndexedDrive))
    drives = {d.id: d for d in drive_result.scalars().all()}

    # Fetch indexed photos (from drives)
    photo_result = await db.execute(
        select(IndexedPhoto)
        .order_by(IndexedPhoto.exif_date.desc().nullslast(), IndexedPhoto.indexed_at.desc())
        .limit(500)
    )
    indexed_photos = photo_result.scalars().all()

    # Build combined list with date key
    all_items: list[tuple[datetime, TimelinePhotoItem]] = []

    for m in media_items:
        date = m.original_date or m.created_date
        item = TimelinePhotoItem(
            id=m.id,
            file_name=m.file_name,
            thumbnail_url=f"/api/media/{m.id}/thumbnail",
            date=date,
            source="upload",
            is_drive_connected=True,
        )
        all_items.append((date or datetime.min, item))

    for p in indexed_photos:
        drive = drives.get(p.drive_id)
        is_connected = drive is not None and __import__("pathlib").Path(drive.path).exists()
        item = TimelinePhotoItem(
            id=p.id,
            file_name=p.file_name,
            thumbnail_url=f"/api/intelligence/thumbnail/{p.id}",
            date=p.exif_date or p.indexed_at,
            source=p.drive_id,
            is_drive_connected=is_connected,
        )
        all_items.append((p.exif_date or p.indexed_at or datetime.min, item))

    # Sort by date descending
    all_items.sort(key=lambda x: x[0], reverse=True)

    # Group by year/month
    from collections import defaultdict
    groups_map: dict[tuple[int, int], list[TimelinePhotoItem]] = defaultdict(list)
    for date, item in all_items:
        if date and date != datetime.min:
            key = (date.year, date.month)
        else:
            key = (0, 0)
        groups_map[key].append(item)

    MONTH_NAMES = ["", "January", "February", "March", "April", "May", "June",
                   "July", "August", "September", "October", "November", "December"]
    groups = []
    for (year, month), items in sorted(groups_map.items(), key=lambda x: x[0], reverse=True):
        label = f"{MONTH_NAMES[month]} {year}" if month > 0 else "Unknown Date"
        start = (page - 1) * page_size
        groups.append(TimelineGroup(
            year=year,
            month=month,
            label=label,
            count=len(items),
            photos=items[start: start + page_size],
        ))

    return TimelineResponse(groups=groups, total=len(all_items))


@router.get("/thumbnail/{photo_id}")
async def get_indexed_thumbnail(
    photo_id: str,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    from fastapi.responses import FileResponse, Response
    from pathlib import Path
    photo = await db.get(IndexedPhoto, photo_id)
    if not photo:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Photo not found")
    if photo.thumbnail_path and Path(photo.thumbnail_path).exists():
        return FileResponse(photo.thumbnail_path, media_type="image/jpeg")
    # Return a placeholder if no thumbnail
    return Response(status_code=204)


@router.post("/search", response_model=SearchResponse)
async def search_photos(
    request: SearchRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> SearchResponse:
    results: list[TimelinePhotoItem] = []

    # Search uploaded media
    query = select(MediaItem).where(
        MediaItem.user_id == current_user.id,
        MediaItem.status == "completed",
    )
    if request.from_date:
        query = query.where(MediaItem.created_date >= request.from_date)
    if request.to_date:
        query = query.where(MediaItem.created_date <= request.to_date)
    if request.query:
        query = query.where(MediaItem.file_name.ilike(f"%{request.query}%"))
    query = query.order_by(MediaItem.created_date.desc()).limit(request.page_size * 10)

    media_result = await db.execute(query)
    for m in media_result.scalars().all():
        results.append(TimelinePhotoItem(
            id=m.id,
            file_name=m.file_name,
            thumbnail_url=f"/api/media/{m.id}/thumbnail",
            date=m.original_date or m.created_date,
            source="upload",
            is_drive_connected=True,
        ))

    # Search by person if requested
    if request.person_id or request.person_name:
        from app.models.person import FaceDetection, Person
        person_query = select(Person)
        if request.person_id:
            person_query = person_query.where(Person.id == request.person_id)
        if request.person_name:
            person_query = person_query.where(Person.name.ilike(f"%{request.person_name}%"))
        person_result = await db.execute(person_query)
        person_ids = [p.id for p in person_result.scalars().all()]

        if person_ids:
            detection_result = await db.execute(
                select(FaceDetection).where(FaceDetection.person_id.in_(person_ids))
            )
            for d in detection_result.scalars().all():
                photo_id = d.indexed_photo_id or d.media_item_id
                if photo_id:
                    item = TimelinePhotoItem(
                        id=photo_id,
                        file_name=photo_id,
                        thumbnail_url=f"/api/intelligence/thumbnail/{photo_id}" if d.indexed_photo_id else f"/api/media/{photo_id}/thumbnail",
                        source="face_search",
                        is_drive_connected=True,
                    )
                    results.append(item)

    total = len(results)
    start = (request.page - 1) * request.page_size
    return SearchResponse(
        items=results[start: start + request.page_size],
        total=total,
        page=request.page,
        page_size=request.page_size,
    )


@router.get("/albums", response_model=AlbumsResponse)
async def get_albums(
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> AlbumsResponse:
    from pathlib import Path
    from collections import defaultdict

    albums: list[AlbumItem] = []

    # Get drive-based albums (group by parent folder within each drive)
    drive_result = await db.execute(select(IndexedDrive))
    drives = drive_result.scalars().all()

    for drive in drives:
        is_connected = Path(drive.path).exists()
        folder_counts: dict[str, int] = defaultdict(int)
        folder_thumbs: dict[str, str] = {}

        photo_result = await db.execute(
            select(IndexedPhoto).where(IndexedPhoto.drive_id == drive.id)
        )
        for photo in photo_result.scalars().all():
            folder = str(Path(photo.file_path).parent)
            folder_counts[folder] += 1
            if folder not in folder_thumbs and photo.thumbnail_path:
                folder_thumbs[folder] = photo.thumbnail_path

        for folder_path, count in sorted(folder_counts.items()):
            thumb = folder_thumbs.get(folder_path)
            albums.append(AlbumItem(
                drive_id=drive.id,
                drive_label=drive.label,
                folder_path=folder_path,
                folder_name=Path(folder_path).name or drive.label,
                photo_count=count,
                thumbnail_url=f"/api/intelligence/thumbnail/{thumb}" if thumb else None,
                is_connected=is_connected,
            ))

    return AlbumsResponse(albums=albums)
