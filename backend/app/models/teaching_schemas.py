from datetime import date
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints

Id = Annotated[int, Field(gt=0, le=2**63 - 1)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class TermForm(BaseModel):
    name: Annotated[Label, Field(max_length=80)]
    starts_on: date
    ends_on: date


class AssignmentForm(BaseModel):
    term_id: Id
    course: Label
    teacher_id: Id


class SessionForm(BaseModel):
    lab_id: Id
    category_code: Annotated[str, Field(min_length=1, max_length=32)]
    start_at: AwareDatetime
    end_at: AwareDatetime
    minimum: Annotated[int, Field(ge=1, le=1000)]


class PlanForm(BaseModel):
    assignment_id: Id
    sessions: Annotated[list[SessionForm], Field(min_length=1, max_length=120)]


class ReviewForm(BaseModel):
    decision: Literal["approve", "reject"]
    opinion: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""


class ChangeForm(BaseModel):
    start_at: AwareDatetime
    end_at: AwareDatetime
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class CollectForm(BaseModel):
    equipment_ids: Annotated[set[Id], Field(min_length=1, max_length=1000)]


class ReturnForm(CollectForm):
    condition: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    needs_review: bool = False

