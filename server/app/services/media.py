from __future__ import annotations

import hashlib
import shutil
from datetime import datetime, time
from pathlib import Path
from typing import Any

import aiofiles
from fastapi import UploadFile
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.encryption import FileEncryptor
from app.models import (
    Album,
    AlbumMedia,
    BackupSession,
    BackupStatus,
    Device,
    DeviceRole,
    MediaItem,
    MediaType,
    ResumableUpload,
    SessionStatus,
    UploadStatus,
    User,
)
from app.schemas import (
    AlbumAddItemsRequest,
    AlbumCreateRequest,
    AlbumResponse,
    BackupSessionResponse,
    BackupSessionUpdateRequest,
    DeviceMetadataUpdateRequest,
    DeviceRegistrationRequest,
    DeviceResponse,
    DeviceSettings,
    DeviceStatsResponse,
    DeviceUpdateRequest,
    FolderInfo,
    FolderListResponse,
    MediaFavoriteRequest,
    MediaHashItem,
    MediaHashListResponse,
    MediaMetadata,
    MediaResponse,
    MediaSearchFilters,
    MediaSearchResponse,
    MediaTagUpdateRequest,
    ResumableChunkResponse,
    ResumableUploadStartRequest,
    ResumableUploadStartResponse,
    RetryHintsResponse,
    StartSessionRequest,
    SystemStatsResponse,
)
from app.storage.manager import StorageManager
from app.storage.thumbnails import generate_thumbnail
from app.utils.id import new_id
from app.utils.media import detect_media_type
from app.utils.pydantic import model_to_dict
from app.utils.time import utc_now

_settings = get_settings()
DEFAULT_STATS = model_to_dict(DeviceStatsResponse())
DEFAULT_RETRY_HINTS = RetryHintsResponse(
    initial_interval_seconds=2,
    max_interval_seconds=60,
    jitter_factor=0.15,
)
CHUNK_BUFFER_SIZE = 2 * 1024 * 1024


class MediaBackupService:
    def __init__(self, session: AsyncSession, storage: StorageManager | None = None) -> None:
        self._session = session
        self._storage = storage or StorageManager()
        self._settings = get_settings()
        self._encryptor = None
        if self._settings.encryption_master_secret:
            key = FileEncryptor.derive_key(
                self._settings.encryption_master_secret,
                self._settings.encryption_salt.encode(),
            )
            self._encryptor = FileEncryptor(key)

    async def register_device(
        self, user: User, payload: DeviceRegistrationRequest
    ) -> DeviceResponse:
        settings_payload = model_to_dict(payload.settings) or model_to_dict(DeviceSettings())
        existing = await self._find_device_by_role(user.id, DeviceRole.client)
        if existing:
            existing.device_name = payload.device_name
            existing.device_model = payload.device_model
            existing.device_identifier = payload.device_identifier
            if payload.nickname is not None:
                existing.nickname = payload.nickname
            existing.settings = self._prepare_settings(settings_payload)
            existing.last_seen = utc_now()
            existing.is_deleted = False
            existing.deleted_at = None
            device = existing
        else:
            device = Device(
                user_id=user.id,
                device_name=payload.device_name,
                device_model=payload.device_model,
                device_identifier=payload.device_identifier,
                nickname=payload.nickname,
                settings=self._prepare_settings(settings_payload),
                stats=DEFAULT_STATS.copy(),
                role=DeviceRole.client.value,
                is_trusted=True,
            )
            self._session.add(device)
            await self._session.flush()
            self._storage.device_path(user.id, user.username, device.id)

        user.primary_device_id = device.id
        await self._session.flush()
        await self._session.commit()
        return self._to_device_response(device)

    async def get_device(self, device_id: str) -> DeviceResponse:
        device = await self._require_device(device_id)
        return self._to_device_response(device)

    async def list_devices(self, user_id: str, include_deleted: bool = False) -> list[DeviceResponse]:
        stmt = select(Device).where(Device.user_id == user_id)
        if not include_deleted:
            stmt = stmt.where(Device.is_deleted.is_(False))
        stmt = stmt.order_by(Device.registered_date.asc())
        result = await self._session.execute(stmt)
        devices = result.scalars().all()
        return [self._to_device_response(device) for device in devices]

    async def get_primary_device(self, user_id: str) -> DeviceResponse:
        device = await self._find_device_by_role(user_id, DeviceRole.client)
        if device is None:
            raise ValueError("Device not found")
        return self._to_device_response(device)

    async def update_device_settings(
        self, device_id: str, payload: DeviceUpdateRequest
    ) -> DeviceResponse:
        device = await self._require_device(device_id)
        if device.is_deleted:
            raise ValueError("Cannot update a deleted device")
        device.settings = self._prepare_settings(model_to_dict(payload.settings))
        device.last_seen = utc_now()
        await self._session.flush()
        await self._session.commit()
        return self._to_device_response(device)

    async def delete_device(self, user: User, device_id: str) -> None:
        device = await self._require_device(device_id)
        if device.user_id != user.id:
            raise ValueError("Device not found for user")
        device.is_deleted = True
        device.deleted_at = utc_now()
        device.is_active = False
        await self._session.flush()
        await self._session.commit()

    async def restore_device(self, user: User, device_id: str) -> DeviceResponse:
        device = await self._require_device(device_id, include_deleted=True)
        if device.user_id != user.id:
            raise ValueError("Device not found for user")
        if not device.is_deleted:
            return self._to_device_response(device)
        device.is_deleted = False
        device.deleted_at = None
        device.is_active = True
        await self._session.flush()
        await self._session.commit()
        return self._to_device_response(device)

    async def update_device_metadata(
        self, user: User, device_id: str, payload: DeviceMetadataUpdateRequest
    ) -> DeviceResponse:
        device = await self._require_device(device_id)
        if device.user_id != user.id:
            raise ValueError("Device not found for user")
        updates = payload.model_dump(exclude_unset=True)
        for field, value in updates.items():
            setattr(device, field, value)
        device.last_seen = utc_now()
        await self._session.flush()
        await self._session.commit()
        return self._to_device_response(device)

    async def bind_host(
        self, user: User, host_identifier: str, host_address: str | None = None
    ) -> None:
        if host_identifier != _settings.host_identifier:
            raise ValueError("Host identifier mismatch")
        if user.host_identifier and user.host_identifier != host_identifier:
            raise ValueError("User already bound to a different host")

        user.host_identifier = host_identifier
        user.host_bound_at = utc_now()
        await self._update_device_host_address(user.id, host_address)

        await self._session.flush()
        await self._session.commit()

    async def unbind_host(self, user: User) -> None:
        user.host_identifier = None
        user.host_bound_at = None
        await self._update_device_host_address(user.id, None)
        await self._session.flush()
        await self._session.commit()

    async def start_session(
        self, user: User, payload: StartSessionRequest
    ) -> BackupSessionResponse:
        device = await self._require_device(payload.device_id)
        if device.user_id != user.id:
            raise ValueError("Device not found for user")

        session = BackupSession(
            user_id=user.id,
            device_id=device.id,
            session_info=model_to_dict(payload.session_info),
        )
        self._session.add(session)
        device.last_seen = utc_now()
        await self._session.flush()
        await self._session.commit()
        return self._to_session_response(session)

    async def get_session(self, session_id: str) -> BackupSessionResponse:
        session = await self._require_session(session_id)
        return self._to_session_response(session)

    async def update_session(
        self, session_id: str, payload: BackupSessionUpdateRequest
    ) -> BackupSessionResponse:
        session = await self._require_session(session_id)
        updates = payload.model_dump(exclude_unset=True)
        for key, value in updates.items():
            setattr(session, key, value)
        if session.status in {SessionStatus.completed, SessionStatus.failed}:
            session.end_time = utc_now()
        await self._session.flush()
        await self._session.commit()
        return self._to_session_response(session)

    async def list_sessions_for_device(self, device_id: str) -> list[BackupSessionResponse]:
        stmt = (
            select(BackupSession)
            .where(BackupSession.device_id == device_id)
            .order_by(BackupSession.start_time.desc())
        )
        result = await self._session.execute(stmt)
        sessions = result.scalars().all()
        return [self._to_session_response(session) for session in sessions]

    async def upload_media(
        self,
        session_id: str,
        file: UploadFile,
        metadata: MediaMetadata | None = None,
    ) -> MediaResponse:
        session = await self._require_session(session_id)
        device = await self._require_device(session.device_id)
        user = await self._require_user(session.user_id)

        contents = await file.read()
        if not contents:
            raise ValueError("File is empty")
        if len(contents) > _settings.max_upload_bytes:
            raise ValueError("File size exceeds limit")

        extension = Path(file.filename or "uploaded").suffix.lower()
        media_type = MediaType(detect_media_type(extension))

        content_hash = hashlib.sha256(contents).hexdigest()
        existing = await self._find_media_by_hash(user.id, content_hash)
        if existing:
            session.total_items += 1
            session.processed_items += 1
            session.skipped_items += 1
            await self._session.flush()
            await self._session.commit()
            return self._to_media_response(existing)

        upload_time = utc_now()

        metadata_dict = model_to_dict(metadata)
        if not metadata_dict.get("file_hash"):
            metadata_dict["file_hash"] = content_hash
        metadata_dict, original_date = self._normalize_metadata(metadata_dict)
        folder_name = metadata_dict.get("folder_name")

        folder_timestamp = original_date or upload_time

        destination, stored_filename = self._storage.unique_media_file_path(
            user_id=user.id,
            username=user.username,
            timestamp=folder_timestamp,
            original_name=file.filename,
            extension=extension,
        )

        final_contents = contents
        if self._encryptor:
            final_contents = self._encryptor.encrypt_bytes(contents)

        async with aiofiles.open(destination, "wb") as buffer:
            await buffer.write(final_contents)

        media_item = MediaItem(
            user_id=session.user_id,
            device_id=session.device_id,
            session_id=session.id,
            file_name=file.filename or stored_filename,
            server_path=str(destination),
            file_extension=extension,
            file_size=len(contents),
            media_type=media_type,
            metadata_json=metadata_dict,
            status=BackupStatus.completed,
            content_hash=content_hash,
            created_date=upload_time,
            original_date=original_date,
            is_encrypted=self._encryptor is not None,
            folder_name=folder_name,
        )
        self._session.add(media_item)

        session.total_items += 1
        session.processed_items += 1
        session.successful_backups += 1
        session.total_size += len(contents)

        stats = (device.stats or DEFAULT_STATS.copy()).copy()
        key = "total_photos" if media_type == MediaType.photo else "total_videos"
        stats[key] = stats.get(key, 0) + 1
        stats["total_size"] = stats.get("total_size", 0) + len(contents)
        stats["successful_backups"] = stats.get("successful_backups", 0) + 1
        stats["last_backup_date"] = utc_now().isoformat()
        device.stats = stats
        device.last_seen = utc_now()

        thumbnail_path: str | None = None
        if media_type == MediaType.photo:
            thumb_dest = self._storage.thumbnail_path(media_item.id)
            try:
                # Pass original contents to avoid re-reading/decrypting from disk
                generate_thumbnail(contents, thumb_dest, encryptor=self._encryptor)
                thumbnail_path = str(thumb_dest)
            except Exception:  # pragma: no cover - thumbnail generation best effort
                thumbnail_path = None
        media_item.thumbnail_path = thumbnail_path

        await self._session.flush()
        await self._session.commit()
        return self._to_media_response(media_item)

    async def start_resumable_upload(
        self, user: User, payload: ResumableUploadStartRequest
    ) -> ResumableUploadStartResponse:
        session = await self._require_session(payload.session_id)
        if session.user_id != user.id:
            raise ValueError("Session not found for user")
        device = await self._require_device(session.device_id)

        upload_id = new_id()
        temp_path = self._storage.temp_upload_path(upload_id)
        metadata_dict = model_to_dict(payload.metadata)
        upload = ResumableUpload(
            id=upload_id,
            user_id=user.id,
            device_id=device.id,
            session_id=session.id,
            file_name=payload.file_name,
            file_extension=Path(payload.file_name).suffix.lower() or ".bin",
            total_size=payload.total_size,
            chunk_size=payload.chunk_size,
            temp_path=str(temp_path),
            metadata_json=metadata_dict,
            status=UploadStatus.pending,
        )
        self._session.add(upload)
        await self._session.flush()
        await self._session.commit()
        return ResumableUploadStartResponse(upload_id=upload.id, chunk_size=upload.chunk_size)

    async def upload_resumable_chunk(
        self, user: User, upload_id: str, chunk: UploadFile
    ) -> ResumableChunkResponse:
        upload = await self._require_resumable_upload(upload_id, user.id)
        if upload.status == UploadStatus.completed:
            raise ValueError("Upload already completed")
        data = await chunk.read()
        if not data:
            raise ValueError("Chunk is empty")
        if upload.uploaded_bytes + len(data) > upload.total_size:
            raise ValueError("Chunk exceeds declared total size")

        async with aiofiles.open(upload.temp_path, "ab") as buffer:
            await buffer.write(data)

        upload.uploaded_bytes += len(data)
        upload.status = UploadStatus.in_progress
        upload.updated_at = utc_now()
        await self._session.flush()
        await self._session.commit()
        return ResumableChunkResponse(
            upload_id=upload.id,
            uploaded_bytes=upload.uploaded_bytes,
            total_size=upload.total_size,
            status=upload.status.value,
        )

    async def complete_resumable_upload(self, user: User, upload_id: str) -> MediaResponse:
        upload = await self._require_resumable_upload(upload_id, user.id)
        if upload.uploaded_bytes != upload.total_size:
            raise ValueError("Upload is incomplete")

        session = await self._require_session(upload.session_id)
        if session.user_id != user.id:
            raise ValueError("Upload does not belong to user")
        device = await self._require_device(upload.device_id)
        target_user = await self._require_user(upload.user_id)

        temp_path = Path(upload.temp_path)
        if not temp_path.exists():
            raise ValueError("Upload data missing on server")

        upload_time = utc_now()

        metadata_dict = (upload.metadata_json or {}).copy()
        metadata_dict, original_date = self._normalize_metadata(metadata_dict)
        folder_name = metadata_dict.get("folder_name")
        folder_timestamp = original_date or upload_time

        destination, _ = self._storage.unique_media_file_path(
            user_id=target_user.id,
            username=target_user.username,
            timestamp=folder_timestamp,
            original_name=upload.file_name,
            extension=upload.file_extension,
        )

        hasher = hashlib.sha256()
        async with aiofiles.open(temp_path, "rb") as src:
            contents = await src.read()
            hasher.update(contents)

        final_contents = contents
        if self._encryptor:
            final_contents = self._encryptor.encrypt_bytes(contents)

        async with aiofiles.open(destination, "wb") as dest:
            await dest.write(final_contents)

        temp_path.unlink(missing_ok=True)

        if not metadata_dict.get("file_hash"):
            metadata_dict["file_hash"] = hasher.hexdigest()
        media_type = MediaType(detect_media_type(upload.file_extension))
        media_item = MediaItem(
            user_id=target_user.id,
            device_id=device.id,
            session_id=session.id,
            file_name=upload.file_name,
            server_path=str(destination),
            file_extension=upload.file_extension,
            file_size=upload.total_size,
            media_type=media_type,
            metadata_json=metadata_dict,
            status=BackupStatus.completed,
            content_hash=metadata_dict["file_hash"],
            created_date=upload_time,
            original_date=original_date,
            is_encrypted=self._encryptor is not None,
            folder_name=folder_name,
        )
        self._session.add(media_item)

        session.total_items += 1
        session.processed_items += 1
        session.successful_backups += 1
        session.total_size += upload.total_size

        stats = (device.stats or DEFAULT_STATS.copy()).copy()
        key = "total_photos" if media_type == MediaType.photo else "total_videos"
        stats[key] = stats.get(key, 0) + 1
        stats["total_size"] = stats.get("total_size", 0) + upload.total_size
        stats["successful_backups"] = stats.get("successful_backups", 0) + 1
        stats["last_backup_date"] = utc_now().isoformat()
        device.stats = stats
        device.last_seen = utc_now()

        upload.status = UploadStatus.completed
        upload.completed_at = utc_now()

        if media_type == MediaType.photo:
            thumb_dest = self._storage.thumbnail_path(media_item.id)
            try:
                generate_thumbnail(contents, thumb_dest, encryptor=self._encryptor)
                media_item.thumbnail_path = str(thumb_dest)
            except Exception as e:
                logging.error(f"Failed to generate thumbnail for {media_item.id}: {e}")

        await self._session.flush()
        await self._session.commit()
        return self._to_media_response(media_item)

    async def get_resumable_upload_status(
        self, user: User, upload_id: str
    ) -> ResumableChunkResponse:
        upload = await self._require_resumable_upload(upload_id, user.id)
        return ResumableChunkResponse(
            upload_id=upload.id,
            uploaded_bytes=upload.uploaded_bytes,
            total_size=upload.total_size,
            status=upload.status.value,
        )

    def get_retry_hints(self) -> RetryHintsResponse:
        return RetryHintsResponse(**DEFAULT_RETRY_HINTS.model_dump())

    async def get_media(self, media_id: str) -> MediaResponse:
        media_item = await self._session.get(MediaItem, media_id)
        if media_item is None:
            raise ValueError("Media item not found")
        return self._to_media_response(media_item)

    async def get_media_content(self, media_id: str) -> bytes:
        media_item = await self._session.get(MediaItem, media_id)
        if media_item is None:
            raise ValueError("Media item not found")
        
        path = Path(media_item.server_path)
        if not path.exists():
            raise ValueError("File not found on disk")
        
        async with aiofiles.open(path, "rb") as f:
            content = await f.read()
        
        if media_item.is_encrypted:
            if not self._encryptor:
                raise ValueError("Server is locked; cannot decrypt media")
            content = self._encryptor.decrypt_bytes(content)
        
        return content

    async def get_thumbnail_content(self, media_id: str) -> bytes:
        media_item = await self._session.get(MediaItem, media_id)
        if media_item is None:
            raise ValueError("Media item not found")
        
        if not media_item.thumbnail_path:
            raise ValueError("Thumbnail not available")
        
        path = Path(media_item.thumbnail_path)
        if not path.exists():
            raise ValueError("Thumbnail file not found on disk")
        
        async with aiofiles.open(path, "rb") as f:
            content = await f.read()
        
        # Thumbnails are encrypted if the main file was encrypted during upload
        if media_item.is_encrypted:
            if not self._encryptor:
                raise ValueError("Server is locked; cannot decrypt thumbnail")
            content = self._encryptor.decrypt_bytes(content)
        
        return content

    async def list_media_for_device(
        self,
        device_id: str,
        page: int = 1,
        page_size: int = 50,
    ) -> list[MediaResponse]:
        stmt = (
            select(MediaItem)
            .where(MediaItem.device_id == device_id)
            .order_by(MediaItem.created_date.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        result = await self._session.execute(stmt)
        media_items = result.scalars().all()
        return [self._to_media_response(item) for item in media_items]

    async def delete_media(self, media_id: str) -> None:
        media_item = await self._session.get(MediaItem, media_id)
        if media_item is None:
            return

        await self._session.delete(media_item)
        await self._session.flush()

        media_path = Path(media_item.server_path)
        if media_path.exists():
            media_path.unlink()
        if media_item.thumbnail_path:
            Path(media_item.thumbnail_path).unlink(missing_ok=True)

        await self._session.commit()

    async def update_media_favorite(
        self, media_id: str, user: User, payload: MediaFavoriteRequest
    ) -> MediaResponse:
        media_item = await self._require_media(media_id, user.id)
        media_item.is_favorite = payload.is_favorite
        await self._session.flush()
        await self._session.commit()
        return self._to_media_response(media_item)

    async def update_media_tags(
        self, media_id: str, user: User, payload: MediaTagUpdateRequest
    ) -> MediaResponse:
        media_item = await self._require_media(media_id, user.id)
        media_item.tags = payload.tags
        await self._session.flush()
        await self._session.commit()
        return self._to_media_response(media_item)

    async def search_media(
        self,
        device_id: str,
        query: str | None = None,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
    ) -> list[MediaResponse]:
        stmt = select(MediaItem).where(MediaItem.device_id == device_id)
        if query:
            stmt = stmt.where(MediaItem.file_name.ilike(f"%{query}%"))
        if from_date:
            stmt = stmt.where(MediaItem.created_date >= from_date)
        if to_date:
            stmt = stmt.where(MediaItem.created_date <= to_date)
        stmt = stmt.order_by(MediaItem.created_date.desc())

        result = await self._session.execute(stmt)
        media_items = result.scalars().all()
        return [self._to_media_response(item) for item in media_items]

    async def search_media_advanced(
        self,
        user_id: str,
        filters: MediaSearchFilters,
        page: int = 1,
        page_size: int = 50,
    ) -> MediaSearchResponse:
        conditions = [MediaItem.user_id == user_id]
        if filters.query:
            pattern = f"%{filters.query}%"
            conditions.append(
                or_(
                    MediaItem.file_name.ilike(pattern),
                    MediaItem.description.ilike(pattern),
                )
            )
        if filters.from_date:
            conditions.append(MediaItem.created_date >= filters.from_date)
        if filters.to_date:
            conditions.append(MediaItem.created_date <= filters.to_date)
        if filters.favorites_only:
            conditions.append(MediaItem.is_favorite.is_(True))
        if filters.tags:
            conditions.append(MediaItem.tags.contains(filters.tags))
        if filters.media_type:
            conditions.append(MediaItem.media_type == filters.media_type)
        if filters.camera_make:
            camera_expr = MediaItem.metadata_json["camera_make"].as_string()
            conditions.append(func.lower(camera_expr).like(f"%{filters.camera_make.lower()}%"))
        if filters.location:
            location_expr = MediaItem.metadata_json["location"].as_string()
            conditions.append(func.lower(location_expr).like(f"%{filters.location.lower()}%"))
        if filters.folder_name:
            conditions.append(MediaItem.folder_name == filters.folder_name)

        stmt = (
            select(MediaItem)
            .where(and_(*conditions))
            .order_by(MediaItem.created_date.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        result = await self._session.execute(stmt)
        items = result.scalars().all()

        count_stmt = select(func.count(MediaItem.id)).where(and_(*conditions))
        total = await self._scalar(count_stmt, default=0)
        return MediaSearchResponse(
            total=total,
            items=[self._to_media_response(item) for item in items],
        )

    async def list_media_hashes(
        self, user_id: str, limit: int = 500, cursor: str | None = None
    ) -> MediaHashListResponse:
        limit = max(1, min(limit, 5000))

        stmt = select(MediaItem).where(MediaItem.user_id == user_id)

        if cursor:
            cursor_item = await self._session.get(MediaItem, cursor)
            if cursor_item is None or cursor_item.user_id != user_id:
                raise ValueError("Invalid cursor")
            stmt = stmt.where(
                or_(
                    MediaItem.created_date < cursor_item.created_date,
                    and_(
                        MediaItem.created_date == cursor_item.created_date,
                        MediaItem.id < cursor_item.id,
                    ),
                )
            )

        stmt = (
            stmt.order_by(MediaItem.created_date.desc(), MediaItem.id.desc())
            .limit(limit)
        )

        result = await self._session.execute(stmt)
        media_items = result.scalars().all()

        total = await self._scalar(
            select(func.count(MediaItem.id)).where(MediaItem.user_id == user_id),
            default=0,
        )

        next_cursor = media_items[-1].id if len(media_items) == limit else None

        return MediaHashListResponse(
            total=total,
            items=[self._to_media_hash_item(item) for item in media_items],
            next_cursor=next_cursor,
        )

    async def list_albums(self, user_id: str) -> list[AlbumResponse]:
        stmt = (
            select(Album)
            .where(Album.user_id == user_id)
            .options(selectinload(Album.media_items))
            .order_by(Album.created_at.desc())
        )
        result = await self._session.execute(stmt)
        albums = result.scalars().all()
        return [self._to_album_response(album) for album in albums]

    async def create_album(self, user_id: str, payload: AlbumCreateRequest) -> AlbumResponse:
        album = Album(
            user_id=user_id,
            name=payload.name,
            description=payload.description,
            cover_media_id=payload.cover_media_id,
        )
        self._session.add(album)
        await self._session.flush()
        await self._session.refresh(album, attribute_names=["media_items"])
        await self._session.commit()
        return self._to_album_response(album)

    async def get_album(self, user_id: str, album_id: str) -> AlbumResponse:
        album = await self._require_album(album_id, user_id)
        return self._to_album_response(album)

    async def delete_album(self, user_id: str, album_id: str) -> None:
        album = await self._require_album(album_id, user_id)
        await self._session.delete(album)
        await self._session.flush()
        await self._session.commit()

    async def add_media_to_album(
        self, user_id: str, album_id: str, payload: AlbumAddItemsRequest
    ) -> AlbumResponse:
        album = await self._require_album(album_id, user_id)
        if not payload.media_ids:
            return self._to_album_response(album)

        stmt = select(MediaItem.id).where(
            MediaItem.user_id == user_id,
            MediaItem.id.in_(payload.media_ids),
        )
        result = await self._session.execute(stmt)
        valid_media_ids = set(result.scalars().all())
        missing = set(payload.media_ids) - valid_media_ids
        if missing:
            raise ValueError("One or more media items not found")

        existing_ids = {link.media_id for link in album.media_items}
        for media_id in valid_media_ids - existing_ids:
            self._session.add(AlbumMedia(album_id=album.id, media_id=media_id))

        album.updated_at = utc_now()
        await self._session.flush()
        await self._session.refresh(album, attribute_names=["media_items"])
        await self._session.commit()
        return self._to_album_response(album)

    async def remove_media_from_album(self, user_id: str, album_id: str, media_id: str) -> AlbumResponse:
        album = await self._require_album(album_id, user_id)
        stmt = select(AlbumMedia).where(
            AlbumMedia.album_id == album.id,
            AlbumMedia.media_id == media_id,
        )
        result = await self._session.execute(stmt)
        album_media = result.scalars().first()
        if album_media:
            await self._session.delete(album_media)
            await self._session.flush()
        album.updated_at = utc_now()
        await self._session.flush()
        await self._session.refresh(album, attribute_names=["media_items"])
        await self._session.commit()
        return self._to_album_response(album)

    async def device_stats(self, device_id: str) -> DeviceStatsResponse:
        device = await self._require_device(device_id)
        stats = device.stats or DEFAULT_STATS.copy()
        return DeviceStatsResponse(**stats)

    async def system_stats(self) -> SystemStatsResponse:
        total_devices = await self._scalar(select(func.count(Device.id)), default=0)
        active_devices = await self._scalar(
            select(func.count(Device.id)).where(Device.is_active.is_(True)),
            default=0,
        )
        total_media_items = await self._scalar(select(func.count(MediaItem.id)), default=0)
        total_photos = await self._scalar(
            select(func.count(MediaItem.id)).where(MediaItem.media_type == MediaType.photo),
            default=0,
        )
        total_videos = await self._scalar(
            select(func.count(MediaItem.id)).where(MediaItem.media_type == MediaType.video),
            default=0,
        )
        total_storage_used = await self._scalar(
            select(func.coalesce(func.sum(MediaItem.file_size), 0)),
            default=0,
        )
        last_activity = await self._scalar(select(func.max(Device.last_seen)), default=None)

        available_storage = 0
        if self._storage.base_path.exists():
            usage = shutil.disk_usage(self._storage.base_path)
            available_storage = usage.free

        return SystemStatsResponse(
            total_devices=total_devices,
            active_devices=active_devices,
            total_media_items=total_media_items,
            total_photos=total_photos,
            total_videos=total_videos,
            total_storage_used=total_storage_used,
            available_storage=available_storage,
            last_backup_activity=last_activity,
        )

    async def _require_device(self, device_id: str, include_deleted: bool = False) -> Device:
        device = await self._session.get(Device, device_id)
        if device is None:
            raise ValueError("Device not found")
        if device.is_deleted and not include_deleted:
            raise ValueError("Device not found")
        return device

    async def _require_user(self, user_id: str) -> User:
        user = await self._session.get(User, user_id)
        if user is None:
            raise ValueError("User not found")
        return user

    async def _find_device_by_role(self, user_id: str, role: DeviceRole) -> Device | None:
        stmt = select(Device).where(
            Device.user_id == user_id,
            Device.role == role.value,
        )
        result = await self._session.execute(stmt)
        return result.scalars().first()

    async def _find_media_by_hash(self, user_id: str, content_hash: str) -> MediaItem | None:
        stmt = select(MediaItem).where(
            MediaItem.user_id == user_id,
            MediaItem.content_hash == content_hash,
        )
        result = await self._session.execute(stmt)
        return result.scalars().first()

    async def _require_session(self, session_id: str) -> BackupSession:
        session = await self._session.get(BackupSession, session_id)
        if session is None:
            raise ValueError("Session not found")
        return session

    async def _scalar(self, stmt, default):
        result = await self._session.execute(stmt)
        value = result.scalar()
        return value if value is not None else default

    async def _update_device_host_address(self, user_id: str, host_address: str | None) -> None:
        device = await self._find_device_by_role(user_id, DeviceRole.client)
        if device:
            device.host_address = host_address

    def _to_device_response(self, device: Device) -> DeviceResponse:
        settings = DeviceSettings(**device.settings)
        stats = DeviceStatsResponse(**(device.stats or DEFAULT_STATS.copy()))
        return DeviceResponse(
            id=device.id,
            user_id=device.user_id,
            device_name=device.device_name,
            device_model=device.device_model,
            device_identifier=device.device_identifier,
            nickname=device.nickname,
            api_key=device.api_key,
            role=DeviceRole(device.role or DeviceRole.client.value),
            host_address=device.host_address,
            registered_date=device.registered_date,
            last_seen=device.last_seen,
            is_active=device.is_active,
            is_trusted=device.is_trusted,
            is_deleted=device.is_deleted,
            deleted_at=device.deleted_at,
            settings=settings,
            stats=stats,
        )

    def _to_session_response(self, session: BackupSession) -> BackupSessionResponse:
        return BackupSessionResponse(
            id=session.id,
            user_id=session.user_id,
            device_id=session.device_id,
            start_time=session.start_time,
            end_time=session.end_time,
            status=session.status,
            total_items=session.total_items,
            processed_items=session.processed_items,
            successful_backups=session.successful_backups,
            failed_backups=session.failed_backups,
            skipped_items=session.skipped_items,
            total_size=session.total_size,
            error_message=session.error_message,
            errors=session.errors,
            session_info=session.session_info,
        )

    async def list_folders(self, user_id: str) -> FolderListResponse:
        stmt = (
            select(
                MediaItem.folder_name,
                func.count(MediaItem.id).label("media_count"),
                func.max(MediaItem.created_date).label("latest_date"),
            )
            .where(MediaItem.user_id == user_id, MediaItem.folder_name.isnot(None))
            .group_by(MediaItem.folder_name)
            .order_by(func.max(MediaItem.created_date).desc())
        )
        result = await self._session.execute(stmt)
        rows = result.all()
        folders = []
        for row in rows:
            cover_stmt = (
                select(MediaItem.id)
                .where(MediaItem.user_id == user_id, MediaItem.folder_name == row.folder_name)
                .order_by(MediaItem.created_date.desc())
                .limit(1)
            )
            cover_result = await self._session.execute(cover_stmt)
            cover_id = cover_result.scalar()
            folders.append(
                FolderInfo(
                    folder_name=row.folder_name,
                    media_count=row.media_count,
                    latest_date=row.latest_date,
                    cover_media_id=cover_id,
                )
            )
        return FolderListResponse(folders=folders)

    def _to_media_response(self, media_item: MediaItem) -> MediaResponse:
        metadata = MediaMetadata(**(media_item.metadata_json or {}))
        return MediaResponse(
            id=media_item.id,
            user_id=media_item.user_id,
            device_id=media_item.device_id,
            session_id=media_item.session_id,
            file_name=media_item.file_name,
            server_path=media_item.server_path,
            file_extension=media_item.file_extension,
            file_size=media_item.file_size,
            content_hash=media_item.content_hash,
            created_date=media_item.created_date,
            original_date=media_item.original_date,
            last_modified_date=media_item.last_modified_date,
            media_type=media_item.media_type,
            description=media_item.description,
            metadata=metadata,
            status=media_item.status,
            error_message=media_item.error_message,
            thumbnail_path=media_item.thumbnail_path,
            is_favorite=media_item.is_favorite,
            is_encrypted=media_item.is_encrypted,
            tags=media_item.tags,
            folder_name=media_item.folder_name,
        )

    def _to_media_hash_item(self, media_item: MediaItem) -> MediaHashItem:
        return MediaHashItem(
            media_id=media_item.id,
            content_hash=media_item.content_hash,
            file_size=media_item.file_size,
            created_date=media_item.created_date,
            original_date=media_item.original_date,
        )

    def _prepare_settings(self, settings: dict) -> dict:
        processed = settings.copy()
        start_time = processed.get("backup_start_time")
        end_time = processed.get("backup_end_time")
        if isinstance(start_time, time):
            processed["backup_start_time"] = start_time.strftime("%H:%M")
        if isinstance(end_time, time):
            processed["backup_end_time"] = end_time.strftime("%H:%M")
        return processed

    def _normalize_metadata(
        self, metadata: dict[str, Any] | None
    ) -> tuple[dict[str, Any], datetime | None]:
        metadata = (metadata or {}).copy()
        original_date = None
        for key in ("captured_at", "original_date"):
            original_date = self._coerce_datetime(metadata.get(key))
            if original_date:
                break
        if not original_date:
            additional = metadata.get("additional_data")
            if isinstance(additional, dict):
                original_date = self._coerce_datetime(additional.get("captured_at"))
        if original_date:
            metadata["captured_at"] = original_date.isoformat()
        return metadata, original_date

    def _coerce_datetime(self, value: Any) -> datetime | None:
        if isinstance(value, datetime):
            return value
        if isinstance(value, str):
            candidate = value.strip()
            if not candidate:
                return None
            if candidate.endswith("Z"):
                candidate = candidate[:-1] + "+00:00"
            try:
                return datetime.fromisoformat(candidate)
            except ValueError:
                return None
        return None

    async def _require_media(self, media_id: str, user_id: str | None = None) -> MediaItem:
        media_item = await self._session.get(MediaItem, media_id)
        if media_item is None:
            raise ValueError("Media item not found")
        if user_id and media_item.user_id != user_id:
            raise ValueError("Media item not found")
        return media_item

    async def _require_album(self, album_id: str, user_id: str) -> Album:
        stmt = (
            select(Album)
            .where(Album.id == album_id, Album.user_id == user_id)
            .options(selectinload(Album.media_items))
        )
        result = await self._session.execute(stmt)
        album = result.scalars().first()
        if album is None:
            raise ValueError("Album not found")
        return album

    async def _require_resumable_upload(self, upload_id: str, user_id: str) -> ResumableUpload:
        upload = await self._session.get(ResumableUpload, upload_id)
        if upload is None or upload.user_id != user_id:
            raise ValueError("Upload not found")
        return upload

    def _to_album_response(self, album: Album) -> AlbumResponse:
        return AlbumResponse(
            id=album.id,
            user_id=album.user_id,
            name=album.name,
            description=album.description,
            cover_media_id=album.cover_media_id,
            is_archived=album.is_archived,
            created_at=album.created_at,
            updated_at=album.updated_at,
            media_ids=[link.media_id for link in (album.media_items or [])],
        )
