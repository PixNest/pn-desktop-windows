from __future__ import annotations
import json
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_current_user, get_session
from app.models import User
from app.models.person import FaceDetection, Person
from app.schemas.intelligence import (
    FaceDetectionResponse,
    MergePeopleRequest,
    PersonResponse,
    PersonUpdate,
    RetrainRequest,
)

router = APIRouter(prefix="/people", tags=["people"])


def _person_to_response(p: Person) -> PersonResponse:
    return PersonResponse(
        id=p.id,
        name=p.name,
        photo_count=p.photo_count,
        confirmed_count=p.confirmed_count,
        is_confirmed=p.is_confirmed,
        thumbnail_path=p.thumbnail_path,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


@router.get("", response_model=list[PersonResponse])
async def list_people(
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> list[PersonResponse]:
    result = await db.execute(select(Person).order_by(Person.photo_count.desc()))
    return [_person_to_response(p) for p in result.scalars().all()]


@router.get("/{person_id}", response_model=PersonResponse)
async def get_person(
    person_id: str,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> PersonResponse:
    person = await db.get(Person, person_id)
    if not person:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Person not found")
    return _person_to_response(person)


@router.put("/{person_id}", response_model=PersonResponse)
async def update_person(
    person_id: str,
    payload: PersonUpdate,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> PersonResponse:
    person = await db.get(Person, person_id)
    if not person:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Person not found")
    person.name = payload.name
    person.is_confirmed = True
    await db.commit()
    await db.refresh(person)
    return _person_to_response(person)


@router.delete("/{person_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_person(
    person_id: str,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> None:
    person = await db.get(Person, person_id)
    if not person:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Person not found")
    await db.delete(person)
    await db.commit()


@router.get("/{person_id}/detections", response_model=list[FaceDetectionResponse])
async def get_person_detections(
    person_id: str,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> list[FaceDetectionResponse]:
    result = await db.execute(
        select(FaceDetection).where(FaceDetection.person_id == person_id).limit(100)
    )
    detections = result.scalars().all()
    return [
        FaceDetectionResponse(
            id=d.id,
            person_id=d.person_id,
            confidence=d.confidence,
            user_confirmed=d.user_confirmed,
            bbox_json=d.bbox_json,
            detected_at=d.detected_at,
            photo_id=d.indexed_photo_id or d.media_item_id,
        )
        for d in detections
    ]


@router.post("/{person_id}/confirm/{detection_id}", response_model=FaceDetectionResponse)
async def confirm_detection(
    person_id: str,
    detection_id: str,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> FaceDetectionResponse:
    detection = await db.get(FaceDetection, detection_id)
    if not detection:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Detection not found")
    detection.person_id = person_id
    detection.user_confirmed = True
    person = await db.get(Person, person_id)
    if person:
        person.confirmed_count = (person.confirmed_count or 0) + 1
    await db.commit()
    await db.refresh(detection)
    return FaceDetectionResponse(
        id=detection.id,
        person_id=detection.person_id,
        confidence=detection.confidence,
        user_confirmed=detection.user_confirmed,
        bbox_json=detection.bbox_json,
        detected_at=detection.detected_at,
        photo_id=detection.indexed_photo_id or detection.media_item_id,
    )


@router.post("/{person_id}/retrain")
async def retrain_person(
    person_id: str,
    payload: RetrainRequest,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> dict:
    """Refine person embedding by averaging confirmed detection embeddings."""
    from app.services.face_engine import average_embedding
    person = await db.get(Person, person_id)
    if not person:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Person not found")

    result = await db.execute(
        select(FaceDetection).where(
            FaceDetection.person_id == person_id,
            FaceDetection.user_confirmed == True,  # noqa: E712
            FaceDetection.id.in_(payload.confirmed_detection_ids),
        )
    )
    detections = result.scalars().all()

    if not detections:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No confirmed detections found")

    embeddings = []
    for d in detections:
        try:
            embeddings.append(json.loads(d.embedding_json))
        except Exception:
            pass

    if embeddings:
        avg = average_embedding(embeddings)
        person.embedding_json = json.dumps(avg)
        person.confirmed_count = len(embeddings)
        await db.commit()

    return {"status": "retrained", "person_id": person_id, "samples_used": len(embeddings)}


@router.post("/merge")
async def merge_people(
    payload: MergePeopleRequest,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
) -> PersonResponse:
    """Merge source_id into target_id — reassigns all detections."""
    source = await db.get(Person, payload.source_id)
    target = await db.get(Person, payload.target_id)
    if not source or not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Person not found")

    # Reassign all detections from source to target
    await db.execute(
        update(FaceDetection)
        .where(FaceDetection.person_id == payload.source_id)
        .values(person_id=payload.target_id)
    )

    # Update counts
    result = await db.execute(
        select(func.count(FaceDetection.id)).where(FaceDetection.person_id == payload.target_id)
    )
    count = result.scalar() or 0
    target.photo_count = count

    await db.delete(source)
    await db.commit()
    await db.refresh(target)
    return _person_to_response(target)
