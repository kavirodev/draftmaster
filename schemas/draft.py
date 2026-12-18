from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DraftCreate(BaseModel):
    title: str | None = None


class DraftUpdate(BaseModel):
    title: str | None = None


class DraftResponse(BaseModel):
    id: int
    user_id: int
    title: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
