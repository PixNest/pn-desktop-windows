"""Face detection and recognition engine with graceful fallback when face_recognition/dlib not installed."""
from __future__ import annotations
import json
import logging
import math
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

try:
    import face_recognition
    import numpy as np
    FACE_RECOGNITION_AVAILABLE = True
    logger.info("face_recognition library loaded successfully")
except ImportError:
    face_recognition = None
    np = None
    FACE_RECOGNITION_AVAILABLE = False
    logger.info("face_recognition not available — face features disabled")


def is_available() -> bool:
    return FACE_RECOGNITION_AVAILABLE


def detect_and_encode(image_path: str) -> list[dict]:
    """
    Detect faces in an image and return their encodings.
    Returns list of dicts: {bbox: [top, right, bottom, left], embedding: [128 floats]}
    """
    if not FACE_RECOGNITION_AVAILABLE:
        return []
    try:
        img = face_recognition.load_image_file(image_path)
        locations = face_recognition.face_locations(img, model="hog")
        encodings = face_recognition.face_encodings(img, locations)
        results = []
        for loc, enc in zip(locations, encodings):
            results.append({
                "bbox": list(loc),
                "embedding": enc.tolist(),
            })
        return results
    except Exception as e:
        logger.warning("Face detection failed for %s: %s", image_path, e)
        return []


def cosine_distance(a: list[float], b: list[float]) -> float:
    """Returns cosine distance [0, 2] between two embeddings. Lower = more similar."""
    if np is not None:
        va = np.array(a)
        vb = np.array(b)
        dot = float(np.dot(va, vb))
        na = float(np.linalg.norm(va))
        nb = float(np.linalg.norm(vb))
        if na == 0 or nb == 0:
            return 2.0
        return float(1.0 - dot / (na * nb))
    # Pure-Python fallback
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 2.0
    return 1.0 - dot / (na * nb)


def euclidean_distance(a: list[float], b: list[float]) -> float:
    """Returns euclidean distance between two face embeddings. face_recognition threshold ~0.6."""
    if np is not None:
        return float(np.linalg.norm(np.array(a) - np.array(b)))
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def distance_to_confidence(distance: float, threshold: float = 0.6) -> float:
    """Convert euclidean distance to a [0, 1] confidence score."""
    if distance <= 0:
        return 1.0
    return max(0.0, min(1.0, 1.0 - distance / threshold))


def average_embedding(embeddings: list[list[float]]) -> list[float]:
    """Average a list of embeddings into one."""
    if not embeddings:
        return []
    if np is not None:
        arr = np.array(embeddings)
        return arr.mean(axis=0).tolist()
    n = len(embeddings)
    return [sum(row[i] for row in embeddings) / n for i in range(len(embeddings[0]))]
