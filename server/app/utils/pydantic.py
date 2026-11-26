from __future__ import annotations

from typing import Any

from pydantic import BaseModel


def model_to_dict(model: BaseModel | None) -> dict[str, Any]:
    if model is None:
        return {}
    return model.model_dump(mode="json")
