# Leave management: the admin Leave page (/admin/leave).
#
# Every team account can apply for its own leave, see and cancel its own
# requests, and see the team calendar of who is off. Approving or rejecting
# needs the "leave" section (Section.leave), which the built-in
# Administrator role has implicitly; an approver can't decide their own
# request unless they are an Administrator, since nobody sits above them.
#
# Administrators mark company holidays, which everyone sees on the calendar.
# Sundays and those holidays aren't counted as leave days.
#
# Approvers are told about new requests (and cancelled approved ones) on the
# bell and by email; the applicant hears back the same way. See
# services/leave_notify.py.
from datetime import date, datetime, time, timedelta, timezone

from beanie.operators import In
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import get_allowed_sections, require_administrator, require_section, require_staff
from app.models import (
    CompanyHoliday,
    CompanyHolidayIdCounter,
    LeaveRequest,
    LeaveRequestIdCounter,
    LeaveStatus,
    LeaveType,
    Section,
    User,
    UserRole,
)
from app.schemas.leave import (
    AddHolidayRequest,
    ApplyLeaveRequest,
    CalendarLeaveItem,
    DecideLeaveRequest,
    HolidayItem,
    LeaveAccessResponse,
    LeaveIdRequest,
    LeaveItem,
    LeaveMessageResponse,
    LeaveTodayResponse,
    TodayPerson,
)
from app.services import leave_notify
from app.services.counters import get_next_id
from app.services.customer_points import today

router = APIRouter(prefix="/admin/leave", tags=["leave"])

# Requests that hold the dates: a new one may not overlap these.
_ACTIVE_STATUSES = [LeaveStatus.pending, LeaveStatus.approved]


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time.min)


SUNDAY = 6  # date.weekday()


def leave_days(start: date, end: date, half_day: bool, holidays: set[date] | frozenset[date] = frozenset()) -> float:
    """Working days the leave covers, both ends included: Sundays and company
    holidays don't count. 0.5 for a half day."""
    days = sum(
        1
        for offset in range((end - start).days + 1)
        if (day := start + timedelta(days=offset)).weekday() != SUNDAY and day not in holidays
    )
    if half_day:
        return 0.5 if days else 0.0
    return float(days)


async def holiday_dates(start: date, end: date) -> set[date]:
    holidays = await CompanyHoliday.find(
        CompanyHoliday.date >= _midnight(start),
        CompanyHoliday.date <= _midnight(end),
    ).to_list()
    return {holiday.date.date() for holiday in holidays}


async def _holidays_for(leaves: list[LeaveRequest]) -> set[date]:
    if not leaves:
        return set()
    return await holiday_dates(min(leave.start_date for leave in leaves).date(), max(leave.end_date for leave in leaves).date())


def display_name(user: User | None) -> str:
    if user is None:
        return "(removed user)"
    return user.name or user.mail


async def can_approve(user: User | None) -> bool:
    if user is None:  # auth disabled locally: the admin screens see everything
        return True
    allowed = await get_allowed_sections(user)
    return allowed is None or Section.leave in allowed


async def _is_administrator(user: User | None) -> bool:
    return user is None or await get_allowed_sections(user) is None


def _require_login(user: User | None) -> User:
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="sign in with your own account to apply for leave",
        )
    return user


async def _users_by_id(user_ids: set[int]) -> dict[int, User]:
    if not user_ids:
        return {}
    return {user.id: user for user in await User.find(In(User.id, sorted(user_ids))).to_list()}


def _to_item(leave: LeaveRequest, users: dict[int, User], holidays: set[date]) -> LeaveItem:
    start, end = leave.start_date.date(), leave.end_date.date()
    return LeaveItem(
        id=leave.id,
        user_id=leave.user_id,
        user_name=display_name(users.get(leave.user_id)),
        leave_type=leave.leave_type,
        start_date=start,
        end_date=end,
        half_day=leave.half_day,
        days=leave_days(start, end, leave.half_day, holidays),
        reason=leave.reason,
        status=leave.status,
        created_at=leave.created_at,
        decided_by=leave.decided_by,
        decided_at=leave.decided_at,
        decision_note=leave.decision_note,
    )


async def _approver_recipients(exclude_user_id: int) -> list[tuple[str, str]]:
    """(name, mail) of every active team account that can approve leave,
    the applicant left out."""
    recipients = []
    for user in await User.find(User.role == UserRole.admin, User.is_active == True).to_list():  # noqa: E712
        if user.id == exclude_user_id:
            continue
        if await can_approve(user):
            recipients.append((display_name(user), user.mail))
    return recipients


async def _get_or_404(leave_id: int) -> LeaveRequest:
    leave = await LeaveRequest.get(leave_id)
    if leave is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="leave request not found")
    return leave


@router.get("/access", response_model=LeaveAccessResponse)
async def get_leave_access(user: User | None = Depends(require_staff)) -> LeaveAccessResponse:
    return LeaveAccessResponse(
        can_approve=await can_approve(user),
        can_apply=user is not None,
        can_manage_holidays=await _is_administrator(user),
    )


@router.get("/mine", response_model=list[LeaveItem])
async def get_my_leave(user: User | None = Depends(require_staff)) -> list[LeaveItem]:
    if user is None:
        return []
    leaves = await LeaveRequest.find(LeaveRequest.user_id == user.id).sort(-LeaveRequest.start_date).to_list()
    holidays = await _holidays_for(leaves)
    return [_to_item(leave, {user.id: user}, holidays) for leave in leaves]


@router.post("/apply", response_model=LeaveItem)
async def apply_for_leave(
    payload: ApplyLeaveRequest,
    current_user: User | None = Depends(require_staff),
) -> LeaveItem:
    user = _require_login(current_user)
    start, end = _midnight(payload.start_date), _midnight(payload.end_date)
    holidays = await holiday_dates(payload.start_date, payload.end_date)
    if leave_days(payload.start_date, payload.end_date, payload.half_day, holidays) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="these dates are all Sundays or company holidays, so there's nothing to apply for",
        )

    clash = await LeaveRequest.find(
        LeaveRequest.user_id == user.id,
        In(LeaveRequest.status, _ACTIVE_STATUSES),
        LeaveRequest.start_date <= end,
        LeaveRequest.end_date >= start,
    ).first_or_none()
    if clash is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"you already have {clash.status.value} leave on some of these dates "
            f"({leave_notify.describe_dates(clash)})",
        )

    leave = LeaveRequest(
        id=await get_next_id(LeaveRequestIdCounter, "next_leave_request_id", LeaveRequest),
        user_id=user.id,
        leave_type=payload.leave_type,
        start_date=start,
        end_date=end,
        half_day=payload.half_day,
        reason=payload.reason.strip(),
        status=LeaveStatus.pending,
        created_at=_now(),
    )
    await leave.insert()
    await leave_notify.leave_requested(leave, display_name(user), await _approver_recipients(user.id))
    return _to_item(leave, {user.id: user}, holidays)


@router.post("/cancel", response_model=LeaveItem)
async def cancel_leave(
    payload: LeaveIdRequest,
    current_user: User | None = Depends(require_staff),
) -> LeaveItem:
    """Withdraws your own request: a pending one at any time, an approved
    one only before it starts (after that it's been taken, and changing the
    record is an approver's call)."""
    user = _require_login(current_user)
    leave = await _get_or_404(payload.id)
    if leave.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="you can only cancel your own leave")
    if leave.status not in _ACTIVE_STATUSES:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"this request is already {leave.status.value}")
    was_approved = leave.status == LeaveStatus.approved
    if was_approved and leave.start_date.date() <= today():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="this leave has already started, so it can't be cancelled here: ask an approver",
        )

    leave.status = LeaveStatus.cancelled
    leave.cancelled_at = _now()
    await leave.save()
    if was_approved:
        await leave_notify.approved_leave_cancelled(leave, display_name(user), await _approver_recipients(user.id))
    return _to_item(leave, {user.id: user}, await _holidays_for([leave]))


@router.get("/calendar", response_model=list[CalendarLeaveItem])
async def get_leave_calendar(
    year: int = Query(ge=2000, le=2100),
    month: int = Query(ge=1, le=12),
    user: User | None = Depends(require_staff),
) -> list[CalendarLeaveItem]:
    """Who is off in a month. Everyone sees approved leave by name and date;
    approvers also see pending requests and each leave's type. Nobody sees
    reasons here."""
    approver = await can_approve(user)
    first = date(year, month, 1)
    after_last = date(year + (month == 12), month % 12 + 1, 1)
    statuses = _ACTIVE_STATUSES if approver else [LeaveStatus.approved]
    leaves = await LeaveRequest.find(
        In(LeaveRequest.status, statuses),
        LeaveRequest.start_date < _midnight(after_last),
        LeaveRequest.end_date >= _midnight(first),
    ).to_list()
    users = await _users_by_id({leave.user_id for leave in leaves})
    return [
        CalendarLeaveItem(
            id=leave.id,
            user_id=leave.user_id,
            user_name=display_name(users.get(leave.user_id)),
            start_date=leave.start_date.date(),
            end_date=leave.end_date.date(),
            half_day=leave.half_day,
            status=leave.status,
            work_from_home=leave.leave_type == LeaveType.work_from_home,
            leave_type=leave.leave_type if approver else None,
        )
        for leave in sorted(leaves, key=lambda leave: (leave.start_date, leave.id))
    ]


@router.get("/requests", response_model=list[LeaveItem])
async def get_leave_requests(
    status_filter: LeaveStatus | None = Query(default=None, alias="status"),
    _: User | None = Depends(require_section(Section.leave)),
) -> list[LeaveItem]:
    """Everyone's requests, for approvers: pending first, then the most
    recent by start date."""
    query = LeaveRequest.find(LeaveRequest.status == status_filter) if status_filter else LeaveRequest.find_all()
    leaves = await query.sort(-LeaveRequest.start_date).limit(500).to_list()
    leaves.sort(key=lambda leave: leave.status != LeaveStatus.pending)
    users = await _users_by_id({leave.user_id for leave in leaves})
    holidays = await _holidays_for(leaves)
    return [_to_item(leave, users, holidays) for leave in leaves]


@router.post("/decide", response_model=LeaveItem)
async def decide_leave(
    payload: DecideLeaveRequest,
    user: User | None = Depends(require_section(Section.leave)),
) -> LeaveItem:
    leave = await _get_or_404(payload.id)
    if leave.status != LeaveStatus.pending:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"this request is already {leave.status.value}")
    if user is not None and leave.user_id == user.id and not await _is_administrator(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="someone else has to decide your own leave request",
        )

    # Claimed atomically, so two approvers clicking at once can't both decide it.
    claimed = await LeaveRequest.get_pymongo_collection().update_one(
        {"_id": leave.id, "status": LeaveStatus.pending.value},
        {"$set": {"status": (LeaveStatus.approved if payload.approve else LeaveStatus.rejected).value}},
    )
    if claimed.modified_count != 1:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="this request has just been decided")

    leave.status = LeaveStatus.approved if payload.approve else LeaveStatus.rejected
    leave.decided_by_user_id = user.id if user is not None else None
    leave.decided_by = display_name(user) if user is not None else ""
    leave.decided_at = _now()
    leave.decision_note = payload.note.strip()
    await leave.save()

    applicant = await User.get(leave.user_id)
    await leave_notify.leave_decided(
        leave, (display_name(applicant), applicant.mail if applicant else ""), payload.approve
    )
    return _to_item(leave, {applicant.id: applicant} if applicant else {}, await _holidays_for([leave]))


# ---------------------------------------------------------------------------
# Today, and company holidays
# ---------------------------------------------------------------------------


@router.get("/today", response_model=LeaveTodayResponse)
async def get_leave_today(user: User | None = Depends(require_staff)) -> LeaveTodayResponse:
    day = today()
    midnight = _midnight(day)
    holiday = await CompanyHoliday.find_one(CompanyHoliday.date == midnight)
    leaves = await LeaveRequest.find(
        LeaveRequest.status == LeaveStatus.approved,
        LeaveRequest.start_date <= midnight,
        LeaveRequest.end_date >= midnight,
    ).to_list()
    users = await _users_by_id({leave.user_id for leave in leaves})
    people = [
        TodayPerson(
            user_id=leave.user_id,
            user_name=display_name(users.get(leave.user_id)),
            half_day=leave.half_day,
            work_from_home=leave.leave_type == LeaveType.work_from_home,
        )
        for leave in sorted(leaves, key=lambda leave: leave.id)
    ]
    return LeaveTodayResponse(
        date=day,
        is_sunday=day.weekday() == SUNDAY,
        holiday=holiday.name if holiday else None,
        people=people,
        me=next((person for person in people if user is not None and person.user_id == user.id), None),
    )


@router.get("/holidays", response_model=list[HolidayItem])
async def get_holidays(
    year: int = Query(ge=2000, le=2100),
    _: User | None = Depends(require_staff),
) -> list[HolidayItem]:
    holidays = await CompanyHoliday.find(
        CompanyHoliday.date >= _midnight(date(year, 1, 1)),
        CompanyHoliday.date <= _midnight(date(year, 12, 31)),
    ).sort(+CompanyHoliday.date).to_list()
    return [HolidayItem(id=holiday.id, date=holiday.date.date(), name=holiday.name) for holiday in holidays]


@router.post("/holidays/add", response_model=HolidayItem)
async def add_holiday(
    payload: AddHolidayRequest,
    user: User | None = Depends(require_administrator),
) -> HolidayItem:
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="give the holiday a name")
    existing = await CompanyHoliday.find_one(CompanyHoliday.date == _midnight(payload.date))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{payload.date.strftime('%d/%m/%Y')} is already a holiday ({existing.name})",
        )
    holiday = CompanyHoliday(
        id=await get_next_id(CompanyHolidayIdCounter, "next_company_holiday_id", CompanyHoliday),
        date=_midnight(payload.date),
        name=name,
        created_by=display_name(user) if user is not None else "",
        created_at=_now(),
    )
    await holiday.insert()
    return HolidayItem(id=holiday.id, date=payload.date, name=holiday.name)


@router.post("/holidays/remove", response_model=LeaveMessageResponse)
async def remove_holiday(
    payload: LeaveIdRequest,
    _: User | None = Depends(require_administrator),
) -> LeaveMessageResponse:
    holiday = await CompanyHoliday.get(payload.id)
    if holiday is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="holiday not found")
    await holiday.delete()
    return LeaveMessageResponse(message=f"{holiday.name} removed")
