# Schema for the #leave_request collection: one team member's request for
# time off, from applying through an approver's decision (routes/leave.py,
# the admin Leave page).
#
# Anyone with a team login applies for their own leave. Approving or
# rejecting needs the "leave" section (Section.leave), which the built-in
# Administrator role has implicitly. There is no balance or quota yet: a
# request is just dates, a type and a reason.
#
# Dates are stored as midnight (Mongo has no plain date type, same
# convention as InvoiceDetails.paid_on) and both ends are inclusive, so a
# one-day leave has start_date == end_date.
from datetime import datetime
from enum import Enum

from beanie import Document


class LeaveType(str, Enum):
    casual = "casual"
    sick = "sick"
    # Working, just not from the office: shown apart on the calendar and not
    # counted as "off".
    work_from_home = "work_from_home"
    # No longer offered (APPLICABLE_LEAVE_TYPES); kept so requests made with
    # them before still load.
    earned = "earned"
    unpaid = "unpaid"
    other = "other"


# The types someone can apply for today.
APPLICABLE_LEAVE_TYPES = (LeaveType.casual, LeaveType.sick, LeaveType.work_from_home)


class LeaveStatus(str, Enum):
    pending = "pending"  # waiting on an approver
    approved = "approved"
    rejected = "rejected"
    # Withdrawn by the person who applied, either while pending or (for an
    # approved one) before it started.
    cancelled = "cancelled"


class LeaveRequest(Document):
    id: int
    user_id: int  # FK -> User.id, the team member taking the leave
    leave_type: LeaveType
    start_date: datetime
    end_date: datetime
    # Only on a single-day request: half of that day.
    half_day: bool = False
    reason: str = ""
    status: LeaveStatus = LeaveStatus.pending
    created_at: datetime
    # Who decided it (the approver's name, or mail), when, and anything they
    # wrote back. Blank while pending.
    decided_by_user_id: int | None = None  # FK -> User.id
    decided_by: str = ""
    decided_at: datetime | None = None
    decision_note: str = ""
    cancelled_at: datetime | None = None

    class Settings:
        name = "leave_request"
