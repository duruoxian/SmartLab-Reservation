"""M02 请求参数别名与响应模型。"""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel

EquipmentStatusFilter = Literal["active", "maintenance", "disabled"]


def _check_page_size(value: int) -> int:
    if value not in (10, 20):
        raise ValueError("page_size must be 10 or 20")
    return value


PageSize = Annotated[int, AfterValidator(_check_page_size)]


class LabSummary(BaseModel):
    id: int
    lab_code: str
    lab_name: str
    location: str
    time_zone: str
    is_active: bool
    equipment_count: int


class CategoryItem(BaseModel):
    code: str
    name: str


class LabsResponse(BaseModel):
    items: list[LabSummary]
    categories: list[CategoryItem]


class LabRef(BaseModel):
    id: int
    lab_name: str


class EquipmentSummary(BaseModel):
    id: int
    equipment_code: str
    equipment_name: str
    model: str | None
    category_code: str
    category_name: str
    lab: LabRef
    display_status: str
    reservable: bool
    suspend_reason: str | None


class OpenHour(BaseModel):
    weekday: int
    opens_at: str
    closes_at: str


class EquipmentDetail(EquipmentSummary):
    specifications: str | None
    usage_note: str | None
    safety_note: str | None
    status: str
    open_hours: list[OpenHour]


class Slot(BaseModel):
    start: str
    end: str
    state: str


class Day(BaseModel):
    date: str
    weekday: int
    open: bool
    slots: list[Slot]


class SlotsResponse(BaseModel):
    time_zone: str
    booking_window: dict[str, str]
    days: list[Day]
