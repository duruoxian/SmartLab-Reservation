from datetime import time
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.models.teaching_schemas import Id, Label

Code = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_-]{1,32}$")]


class HoursForm(BaseModel):
    weekday: Annotated[int, Field(ge=1, le=7)]
    opens_at: time
    closes_at: time


class LabForm(BaseModel):
    lab_code: Code
    lab_name: Label
    location: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    time_zone: Annotated[str, Field(max_length=64)] = "Asia/Shanghai"
    is_active: bool = True
    open_hours: Annotated[list[HoursForm] | None, Field(max_length=49)] = None


class EquipmentForm(BaseModel):
    equipment_code: Code
    equipment_name: Label
    lab_id: Id
    category_code: Code
    model: Annotated[str | None, Field(max_length=64)] = None
    specifications: Annotated[str | None, Field(max_length=4000)] = None
    usage_note: Annotated[str | None, Field(max_length=4000)] = None
    safety_note: Annotated[str | None, Field(max_length=4000)] = None
    status: Literal["active", "maintenance", "disabled"] = "active"


class StatusForm(BaseModel):
    enabled: bool

