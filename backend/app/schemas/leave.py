from datetime import date, datetime

from pydantic import BaseModel, Field, model_validator

from app.models import APPLICABLE_LEAVE_TYPES, LeaveStatus, LeaveType


class ApplyLeaveRequest(BaseModel):
    leave_type: LeaveType
    start_date: date
    end_date: date
    half_day: bool = False
    reason: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def _check_dates(self) -> "ApplyLeaveRequest":
        if self.leave_type not in APPLICABLE_LEAVE_TYPES:
            raise ValueError("choose casual, sick or work from home")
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
    # Everyone sees whether it's work from home (working, just not in the
    # office), so the calendar can show it apart from time off.
    work_from_home: bool = False
    leave_type: LeaveType | None = None


class LeaveAccessResponse(BaseModel):
    # Whether the caller may approve/reject (has the leave section).
    can_approve: bool
    # Whether the caller may mark company holidays (Administrators only).
    can_manage_holidays: bool = False
    # Whether the caller has a real login to apply with (False only when
    # auth is disabled locally).
    can_apply: bool


class LeaveMessageResponse(BaseModel):
    message: str


class HolidayItem(BaseModel):
    id: int
    date: date
    name: str


class AddHolidayRequest(BaseModel):
    date: date
    name: str = Field(min_length=1, max_length=120)


class TodayPerson(BaseModel):
    user_id: int
    user_name: str
    half_day: bool
    work_from_home: bool


class LeaveTodayResponse(BaseModel):
    """Who is off (or working from home) today, for the strip at the top of
    the Leave page. Approved leave only."""

    date: date
    is_sunday: bool
    holiday: str | None
    people: list[TodayPerson]
    # The caller's own approved leave today, if any.
    me: TodayPerson | None
