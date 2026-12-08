from datetime import date, datetime

from pydantic import BaseModel, Field, model_validator

from app.models import LeaveStatus, LeaveType


class ApplyLeaveRequest(BaseModel):
    leave_type: LeaveType
    start_date: date
    end_date: date
    half_day: bool = False
    reason: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def _check_dates(self) -> "ApplyLeaveRequest":
        if self.end_date < self.start_date:
            raise ValueError("the leave can't end before it starts")
        if self.half_day and self.end_date != self.start_date:
            raise ValueError("a half day can only be a single day")
        if (self.end_date - self.start_date).days > 89:
            raise ValueError("one request can cover at most 90 days")
        return self


class LeaveIdRequest(BaseModel):
    id: int


class DecideLeaveRequest(BaseModel):
    id: int
    approve: bool
    note: str = Field(default="", max_length=1000)


class LeaveItem(BaseModel):
    id: int
    user_id: int
    user_name: str
    leave_type: LeaveType
    start_date: date
    end_date: date
    half_day: bool
    days: float
    reason: str
    status: LeaveStatus
    created_at: datetime
    decided_by: str
    decided_at: datetime | None
    decision_note: str


class CalendarLeaveItem(BaseModel):
    """One leave on the team calendar. No reason, and the type and pending
    requests only for approvers, so everyone can see who is off without
    seeing why."""

    id: int
    user_id: int
    user_name: str
    start_date: date
    end_date: date
    half_day: bool
    status: LeaveStatus
    leave_type: LeaveType | None = None


class LeaveAccessResponse(BaseModel):
    # Whether the caller may approve/reject (has the leave section).
    can_approve: bool
    # Whether the caller has a real login to apply with (False only when
    # auth is disabled locally).
    can_apply: bool


class LeaveMessageResponse(BaseModel):
    message: str
