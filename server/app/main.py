from __future__ import annotations

import asyncio
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from app.api.routers import auth, clients, device, health, host, media, profile, session, stats
from app.api.routers import drives, intelligence, people
from app.core.config import get_settings
from app.core.discovery import DiscoveryService
from app.core.security import decode_token
from app.db.init_db import init_db
from app.db.session import async_session_factory
from app.models import Device, User
from app.state.client_tracker import record_client

settings = get_settings()
_user_cache: dict[str, str] = {}
_device_cache: dict[str, str] = {}


def _extract_device_name_from_ua(user_agent: str) -> str | None:
    """Extract device name from User-Agent string."""
    if not user_agent:
        return None
    
    ua = user_agent.lower()
    
    # iOS devices
    if "iphone" in ua:
        # Try to extract version
        iphone_match = re.search(r'iphone os (\d+)', ua)
        if iphone_match:
            version = iphone_match.group(1)
            return f"iPhone (iOS {version})"
        return "iPhone"
    elif "ipad" in ua:
        ipad_match = re.search(r'os (\d+)', ua)
        if ipad_match:
            version = ipad_match.group(1)
            return f"iPad (iPadOS {version})"
        return "iPad"
    
    # Android devices - try to extract model
    if "android" in ua:
        # Pattern 1: Look for device model after "Android X.X;" like "Samsung SM-G991B"
        model_match = re.search(r'android\s+[\d.]+;?\s+([^\)]*?)(?:\s+build|\))', ua)
        if model_match:
            model_str = model_match.group(1).strip()
            # Clean up the model string
            if model_str and len(model_str) > 2:
                # Remove excessive manufacturer names and clean up
                parts = model_str.split(';')
                if parts:
                    model = parts[0].strip()
                    # Try to extract common manufacturer patterns
                    if 'sm-' in model.lower():  # Samsung
                        return f"Samsung {model.upper()}"
                    elif 'moto' in model.lower():  # Motorola
                        return f"Motorola {model.title()}"
                    elif 'pixel' in model.lower():  # Google Pixel
                        return f"Pixel {model.title()}"
                    elif 'xiaomi' in model.lower() or 'redmi' in model.lower():
                        return f"{model.title()}"
                    elif 'oppo' in model.lower() or 'vivo' in model.lower() or 'oneplus' in model.lower():
                        return f"{model.title()}"
                    elif len(model) > 3:
                        return f"{model.title()}"
        
        # Pattern 2: Try to find model number patterns like "sm-g991b"
        pattern_match = re.search(r'([a-z]{2}-[a-z]\d{3,4}[a-z]?)', ua)
        if pattern_match:
            model = pattern_match.group(1).upper()
            return f"Samsung {model}"
        
        # Pattern 3: Look for build fingerprint
        build_match = re.search(r'build/([a-z0-9_.]+)', ua)
        if build_match:
            return f"Android Device"
        
        # Fallback: just detect Android version
        android_match = re.search(r'android\s+([\d.]+)', ua)
        if android_match:
            version = android_match.group(1)
            return f"Android {version}"
        
        return "Android Device"
    
    # Desktop browsers
    if "macintosh" in ua or "mac os" in ua:
        return "Mac"
    elif "windows" in ua:
        return "Windows PC"
    elif "linux" in ua:
        return "Linux Device"
    
    return None


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    discovery = DiscoveryService()
    discovery.start()

    settings = get_settings()
    from app.services.thumbnail_service import ThumbnailService
    from app.services.background_worker import BackgroundWorker, TaskType, _set_worker
    from app.services.drive_watcher import DriveWatcher

    thumbnail_svc = ThumbnailService(settings.thumbnails_cache_dir)
    worker = BackgroundWorker()

    # Register task handlers
    async def handle_thumbnail(payload: dict) -> None:
        photo_id = payload.get("photo_id")
        source_path = payload.get("source_path")
        if photo_id and source_path:
            from app.db.session import async_session_factory
            result = await thumbnail_svc.generate(source_path, photo_id)
            if result:
                async with async_session_factory() as db:
                    from app.models.photo import IndexedPhoto, PhotoIndexStatus
                    photo = await db.get(IndexedPhoto, photo_id)
                    if photo:
                        photo.thumbnail_path = result
                        photo.index_status = PhotoIndexStatus.thumbnailed
                        await db.commit()

    async def handle_face_detect(payload: dict) -> None:
        from app.services.face_engine import detect_and_encode, distance_to_confidence, FACE_RECOGNITION_AVAILABLE
        if not FACE_RECOGNITION_AVAILABLE:
            return
        photo_id = payload.get("photo_id")
        source_path = payload.get("source_path")
        if not photo_id or not source_path:
            return
        import json
        from app.db.session import async_session_factory
        from app.models.person import FaceDetection, Person
        from app.models.photo import IndexedPhoto, PhotoIndexStatus
        from app.utils.id import new_id as _new_id

        detections = detect_and_encode(source_path)
        async with async_session_factory() as db:
            from sqlalchemy import select
            for det in detections:
                embedding = det["embedding"]
                bbox = det["bbox"]
                # Find matching person
                persons_result = await db.execute(select(Person).where(Person.embedding_json.isnot(None)))
                persons = persons_result.scalars().all()
                best_person = None
                best_distance = float("inf")
                for person in persons:
                    try:
                        person_emb = json.loads(person.embedding_json)
                        from app.services.face_engine import euclidean_distance
                        dist = euclidean_distance(embedding, person_emb)
                        if dist < best_distance:
                            best_distance = dist
                            best_person = person
                    except Exception:
                        pass

                threshold = 0.6
                confidence = distance_to_confidence(best_distance, threshold)
                auto_threshold = settings.face_confidence_auto_assign

                if best_person and best_distance <= threshold:
                    person_id = best_person.id
                    user_confirmed = confidence >= auto_threshold
                else:
                    # New person cluster
                    new_person = Person(
                        id=_new_id(),
                        embedding_json=json.dumps(embedding),
                        photo_count=1,
                    )
                    db.add(new_person)
                    await db.flush()
                    person_id = new_person.id
                    user_confirmed = False
                    confidence = 0.0

                face_det = FaceDetection(
                    id=_new_id(),
                    indexed_photo_id=photo_id,
                    person_id=person_id,
                    embedding_json=json.dumps(embedding),
                    confidence=confidence,
                    user_confirmed=user_confirmed,
                    bbox_json=json.dumps(bbox),
                )
                db.add(face_det)

                # Update person photo count
                if best_person and best_distance <= threshold:
                    best_person.photo_count = (best_person.photo_count or 0) + 1

            photo = await db.get(IndexedPhoto, photo_id)
            if photo:
                photo.index_status = PhotoIndexStatus.face_detected
            await db.commit()

    async def handle_drive_index(payload: dict) -> None:
        import os
        from pathlib import Path
        from app.db.session import async_session_factory
        from app.models.drive import DriveStatus, IndexedDrive
        from app.models.photo import IndexedPhoto
        from app.utils.id import new_id as _new_id

        drive_id = payload.get("drive_id")
        if not drive_id:
            return

        PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".webp", ".heic", ".heif"}

        async with async_session_factory() as db:
            drive = await db.get(IndexedDrive, drive_id)
            if not drive:
                return
            drive_path = Path(drive.path)
            if not drive_path.exists():
                drive.status = DriveStatus.disconnected
                await db.commit()
                return

            drive.status = DriveStatus.indexing
            await db.commit()

            count = 0
            from sqlalchemy import select
            for root, _, files in os.walk(str(drive_path)):
                for fname in files:
                    ext = os.path.splitext(fname)[1].lower()
                    if ext not in PHOTO_EXTS:
                        continue
                    fpath = os.path.join(root, fname)
                    # Check if already indexed
                    existing = await db.execute(
                        select(IndexedPhoto).where(IndexedPhoto.file_path == fpath)
                    )
                    if existing.scalars().first():
                        continue
                    photo = IndexedPhoto(
                        id=_new_id(),
                        drive_id=drive_id,
                        file_path=fpath,
                        file_name=fname,
                        file_size=os.path.getsize(fpath),
                    )
                    db.add(photo)
                    count += 1
                    if count % 100 == 0:
                        await db.commit()
                    # Enqueue thumbnail generation
                    await worker.enqueue(TaskType.thumbnail, {"photo_id": photo.id, "source_path": fpath})

            await db.commit()
            # Update drive stats
            drive = await db.get(IndexedDrive, drive_id)
            if drive:
                from sqlalchemy import func
                total_result = await db.execute(
                    select(func.count(IndexedPhoto.id)).where(IndexedPhoto.drive_id == drive_id)
                )
                drive.total_photos = total_result.scalar() or 0
                from app.models.photo import PhotoIndexStatus
                indexed_result = await db.execute(
                    select(func.count(IndexedPhoto.id)).where(
                        IndexedPhoto.drive_id == drive_id,
                        IndexedPhoto.index_status != PhotoIndexStatus.pending,
                    )
                )
                drive.indexed_photos = indexed_result.scalar() or 0
                drive.status = DriveStatus.connected
                from app.utils.time import utc_now
                drive.last_indexed_at = utc_now()
                await db.commit()

    worker.register_handler(TaskType.thumbnail, handle_thumbnail)
    worker.register_handler(TaskType.face_detect, handle_face_detect)
    worker.register_handler(TaskType.drive_index, handle_drive_index)
    _set_worker(worker)
    await worker.start()

    # Drive watcher
    loop = asyncio.get_running_loop()

    def _on_new_file(drive_id: str, file_path: str) -> None:
        worker.enqueue_sync(TaskType.thumbnail, {"drive_id": drive_id, "source_path": file_path}, loop)

    watcher = DriveWatcher(_on_new_file)
    watcher.start()

    # Watch all existing connected drives
    from app.db.session import async_session_factory
    from app.models.drive import IndexedDrive
    from sqlalchemy import select
    async with async_session_factory() as db:
        drives_result = await db.execute(select(IndexedDrive))
        for drive in drives_result.scalars().all():
            watcher.watch_drive(drive.id, drive.path)

    yield

    watcher.stop()
    await worker.stop()
    discovery.stop()


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.include_router(auth.router, prefix=settings.api_prefix)
app.include_router(device.router, prefix=settings.api_prefix)
app.include_router(session.router, prefix=settings.api_prefix)
app.include_router(media.router, prefix=settings.api_prefix)
app.include_router(stats.router, prefix=settings.api_prefix)
app.include_router(health.router, prefix=settings.api_prefix)
app.include_router(host.router, prefix=settings.api_prefix)
app.include_router(profile.router, prefix=settings.api_prefix)
app.include_router(clients.router, prefix=settings.api_prefix)
app.include_router(drives.router, prefix=settings.api_prefix)
app.include_router(people.router, prefix=settings.api_prefix)
app.include_router(intelligence.router, prefix=settings.api_prefix)


@app.middleware("http")
async def track_clients(request: Request, call_next):
    try:
        # Ignore desktop-internal polling / health checks to avoid cluttering clients list.
        if request.headers.get("x-pixnest-internal"):
            return await call_next(request)

        ip = request.client.host if request.client else "unknown"
        if ip.startswith("127.") or ip in {"::1", "localhost", "0.0.0.0"}:
            return await call_next(request)
        ua = request.headers.get("user-agent", "")
        device_name = request.headers.get("x-device-name") or request.headers.get("x-device") or request.headers.get("x-pixnest-device")
        user_name = request.headers.get("x-user-name") or request.headers.get("x-user") or request.headers.get("x-pixnest-user")

        # If no device name provided, try to extract from User-Agent first
        if not device_name:
            device_name = _extract_device_name_from_ua(ua)
        
        # If still no device name, try to look it up from registered devices
        if not device_name:
            auth_header = request.headers.get("Authorization")
            if auth_header and auth_header.startswith("Bearer "):
                token = auth_header.split(" ")[1]
                try:
                    claims = decode_token(token)
                    user_id = claims.get("sub")
                    if user_id:
                        # Check cache first
                        cache_key = f"{user_id}:{ip}"
                        if cache_key in _device_cache:
                            device_name = _device_cache[cache_key]
                        else:
                            # Look up device name from database
                            async with async_session_factory() as session:
                                # Try to find a device that matches this user and might be from this IP
                                # Since we don't have IP stored in devices, we'll use the most recent device for this user
                                from sqlalchemy import select
                                stmt = select(Device).where(Device.user_id == user_id, Device.is_deleted == False).order_by(Device.last_seen.desc()).limit(1)
                                result = await session.execute(stmt)
                                device = result.scalars().first()
                                if device:
                                    device_name = device.device_name
                                    _device_cache[cache_key] = device_name
                except Exception:
                    pass

        if not user_name:
            auth_header = request.headers.get("Authorization")
            if auth_header and auth_header.startswith("Bearer "):
                token = auth_header.split(" ")[1]
                try:
                    claims = decode_token(token)
                    user_id = claims.get("sub")
                    if user_id:
                        if user_id in _user_cache:
                            user_name = _user_cache[user_id]
                        else:
                            async with async_session_factory() as session:
                                user = await session.get(User, user_id)
                                if user:
                                    user_name = user.username
                                    _user_cache[user_id] = user_name
                except Exception:
                    pass

        record_client(ip, ua, request.url.path, device_name=device_name, user_name=user_name)
    except Exception:
        pass
    return await call_next(request)
