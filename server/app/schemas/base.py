from pydantic import BaseModel


class APIModel(BaseModel):
    model_config = {
        "populate_by_name": True,
        "from_attributes": True,
    }
