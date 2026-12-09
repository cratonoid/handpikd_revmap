# Unit tests for leave management (app/api/routes/leave.py): what a request
# may be, who can decide it, and when it can be withdrawn. Queries are
# stubbed, as in the other route tests, since there is no live Mongo here.
import asyncio
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.routes import leave as leave_routes
from app.models import LeaveStatus, LeaveType
from app.schemas.leave import ApplyLeaveRequest, DecideLeaveRequest, LeaveIdRequest


@pytest.fixture(autouse=True)
def _no_company_holidays(monkeypatch):
    # The routes look company holidays up to count leave days; none here.
    async def no_holidays(start, end):
        return set()

    monkeypatch.setattr(leave_routes, "holiday_dates", no_holidays)


def _apply(**overrides) -> ApplyLeaveRequest:
    fields = dict(leave_type=LeaveType.casual, start_date=date(2026, 12, 14), end_date=date(2026, 12, 16))
    fields.update(overrides)
    return ApplyLeaveRequest(**fields)


# --- what a request may be --------------------------------------------------------


def test_days_count_both_ends():
    assert leave_routes.leave_days(date(2026, 12, 14), date(2026, 12, 16), False) == 3.0
    assert leave_routes.leave_days(date(2026, 12, 14), date(2026, 12, 14), False) == 1.0
    assert leave_routes.leave_days(date(2026, 12, 14), date(2026, 12, 14), True) == 0.5


def test_sundays_and_company_holidays_are_not_leave_days():
    # Mon 14 Dec 2026 to Mon 21 Dec: 8 calendar days, one Sunday (20th).
    assert leave_routes.leave_days(date(2026, 12, 14), date(2026, 12, 21), False) == 7.0
    assert leave_routes.leave_days(date(2026, 12, 14), date(2026, 12, 21), False, {date(2026, 12, 15)}) == 6.0
    # Only a Sunday, or only a holiday: nothing to take.
    assert leave_routes.leave_days(date(2026, 12, 20), date(2026, 12, 20), False) == 0.0
    assert leave_routes.leave_days(date(2026, 12, 25), date(2026, 12, 25), True, {date(2026, 12, 25)}) == 0.0


@pytest.mark.parametrize("leave_type", [LeaveType.casual, LeaveType.sick, LeaveType.work_from_home])
def test_can_apply_for_the_current_types(leave_type):
    assert _apply(leave_type=leave_type).leave_type == leave_type


@pytest.mark.parametrize("leave_type", [LeaveType.earned, LeaveType.unpaid, LeaveType.other])
def test_retired_types_can_no_longer_be_applied_for(leave_type):
    with pytest.raises(ValidationError):
        _apply(leave_type=leave_type)


def test_a_leave_cant_end_before_it_starts():
    with pytest.raises(ValidationError):
        _apply(start_date=date(2026, 12, 16), end_date=date(2026, 12, 14))


def test_a_half_day_is_a_single_day():
    assert _apply(end_date=date(2026, 12, 14), half_day=True).half_day
    with pytest.raises(ValidationError):
        _apply(half_day=True)


def test_one_request_is_capped_at_ninety_days():
    _apply(end_date=date(2027, 3, 13))  # 90 days
    with pytest.raises(ValidationError):
        _apply(end_date=date(2027, 3, 14))


def test_applying_needs_a_real_login():
    with pytest.raises(HTTPException) as error:
        asyncio.run(leave_routes.apply_for_leave(_apply(), None))
    assert error.value.status_code == 400


# --- deciding and cancelling ---------------------------------------------------------


class _StubLeave(SimpleNamespace):
    async def save(self) -> None:
        self.saves = getattr(self, "saves", 0) + 1


def _leave(**overrides) -> _StubLeave:
    fields = dict(
        id=4,
        user_id=10,
        leave_type=LeaveType.sick,
        start_date=datetime(2026, 12, 14),
        end_date=datetime(2026, 12, 15),
        half_day=False,
        reason="flu",
        status=LeaveStatus.pending,
        created_at=datetime(2026, 12, 8),
        decided_by_user_id=None,
        decided_by="",
        decided_at=None,
        decision_note="",
        cancelled_at=None,
    )
    fields.update(overrides)
    return _StubLeave(**fields)


def _user(user_id: int) -> SimpleNamespace:
    return SimpleNamespace(id=user_id, name=f"User {user_id}", mail=f"u{user_id}@example.com")


@pytest.fixture
def stub(monkeypatch):
    holder: dict = {"notices": []}

    class _Collection:
        async def update_one(self, query, _update):
            leave = holder["leave"]
            matched = leave.status.value == query["status"]
            return SimpleNamespace(modified_count=1 if matched else 0)

    class _Leaves:
        @classmethod
        async def get(cls, _id):
            return holder.get("leave")

        @classmethod
        def get_pymongo_collection(cls):
            return _Collection()

    class _Users:
        @classmethod
        async def get(cls, user_id):
            return _user(user_id)

    async def _record(*args, **_kwargs):
        holder["notices"].append(args)

    async def _no_approvers(_exclude):
        return []

    monkeypatch.setattr(leave_routes, "LeaveRequest", _Leaves)
    monkeypatch.setattr(leave_routes, "User", _Users)
    monkeypatch.setattr(leave_routes.leave_notify, "leave_decided", _record)
    monkeypatch.setattr(leave_routes.leave_notify, "approved_leave_cancelled", _record)
    monkeypatch.setattr(leave_routes, "_approver_recipients", _no_approvers)
    monkeypatch.setattr(leave_routes, "today", lambda: date(2026, 12, 8))

    def _make(administrator: bool = False, **overrides):
        async def _sections(_user):
            return None if administrator else {leave_routes.Section.leave}

        monkeypatch.setattr(leave_routes, "get_allowed_sections", _sections)
        holder["leave"] = _leave(**overrides)
        return holder

    return _make


def _decide(approver, approve=True):
    return asyncio.run(leave_routes.decide_leave(DecideLeaveRequest(id=4, approve=approve, note=" ok "), approver))


def test_an_approver_approves_a_pending_request_and_the_applicant_is_told(stub):
    holder = stub()

    item = _decide(_user(20))

    assert item.status == LeaveStatus.approved
    assert holder["leave"].decided_by == "User 20"
    assert holder["leave"].decision_note == "ok"
    assert len(holder["notices"]) == 1


def test_an_approver_cant_decide_their_own_request(stub):
    holder = stub(user_id=20)

    with pytest.raises(HTTPException) as error:
        _decide(_user(20))

    assert error.value.status_code == 403
    assert holder["leave"].status == LeaveStatus.pending


def test_an_administrator_can_decide_their_own_request(stub):
    stub(administrator=True, user_id=20)
    assert _decide(_user(20), approve=False).status == LeaveStatus.rejected


def test_a_decided_request_cant_be_decided_again(stub):
    stub(status=LeaveStatus.rejected)
    with pytest.raises(HTTPException) as error:
        _decide(_user(20))
    assert error.value.status_code == 409


def _cancel(user):
    return asyncio.run(leave_routes.cancel_leave(LeaveIdRequest(id=4), user))


def test_you_can_withdraw_your_pending_request(stub):
    holder = stub()
    assert _cancel(_user(10)).status == LeaveStatus.cancelled
    assert holder["notices"] == []  # nobody had approved anything yet


def test_cancelling_approved_leave_before_it_starts_tells_the_approvers(stub):
    holder = stub(status=LeaveStatus.approved)
    assert _cancel(_user(10)).status == LeaveStatus.cancelled
    assert len(holder["notices"]) == 1


def test_approved_leave_that_has_started_cant_be_cancelled_here(stub):
    stub(status=LeaveStatus.approved, start_date=datetime(2026, 12, 8))
    with pytest.raises(HTTPException) as error:
        _cancel(_user(10))
    assert error.value.status_code == 409


def test_you_cant_cancel_someone_elses_leave(stub):
    stub()
    with pytest.raises(HTTPException) as error:
        _cancel(_user(11))
    assert error.value.status_code == 403
