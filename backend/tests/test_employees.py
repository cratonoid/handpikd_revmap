# Unit tests for Accounts → Employees (app/api/routes/employees.py): pay
# lines, and the payslip built from a month's salary record. No Mongo needed.
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.routes import employees
from app.models import PayLine
from app.schemas.employees import DisbursementPayslipRequest, PayLineIn


def _lines(*pairs):
    return [PayLineIn(label=label, amount=Decimal(str(amount))) for label, amount in pairs]


def test_pay_lines_drop_blank_rows_and_total_up():
    earnings, deductions, totals = employees._clean_pay_lines(
        _lines(("Basic", 20000), ("HRA", "8000.505"), ("", 0)), _lines(("Professional tax", 200)), require_earning=True
    )
    assert [(line.label, line.amount) for line in earnings] == [("Basic", 20000.0), ("HRA", 8000.51)]
    assert [line.label for line in deductions] == ["Professional tax"]
    assert totals.net == Decimal("27800.51")
    assert employees._net(earnings, deductions) == 27800.51


@pytest.mark.parametrize(
    "earnings, deductions",
    [
        (_lines(("Basic", 100)), _lines(("Advance", 500))),  # more deducted than earned
        (_lines(("", 100)), []),  # an amount with no name
        (_lines(("Basic", -1)), []),
    ],
)
def test_pay_lines_that_make_no_sense_are_refused(earnings, deductions):
    with pytest.raises(HTTPException) as caught:
        employees._clean_pay_lines(earnings, deductions, require_earning=True)
    assert caught.value.status_code == 400


def test_an_employee_can_be_saved_before_their_salary_is_known():
    assert employees._clean_pay_lines([], [], require_earning=False) == ([], [], None)
    with pytest.raises(HTTPException):
        employees._clean_pay_lines([], [], require_earning=True)


def test_payslip_is_built_from_the_months_own_lines():
    # Stand-ins: a Beanie Document can't be built without a database.
    employee = SimpleNamespace(
        id=1,
        name="Priya Shah",
        mail="priya@example.com",
        employee_code="HP-01",
        designation="Designer",
        pan="ABCDE1234F",
        department="",
        date_of_joining=None,
        bank_account="",
        earnings=[PayLine(label="Basic", amount=99999)],  # changed since: must not leak in
    )
    record = SimpleNamespace(
        id=5,
        employee_id=1,
        year=2026,
        month=11,
        earnings=[PayLine(label="Basic", amount=25000.5)],
        deductions=[PayLine(label="PT", amount=200)],
        net_pay=24800.5,
        paid_days=29.5,
        working_days=30,
        paid_on=datetime(2026, 12, 1),
        payment_mode="Bank transfer",
        note="",
    )
    request = employees.payslip_request(employee, record, DisbursementPayslipRequest(id=5, signatory_name="A"))
    assert (request.year, request.month, request.employee_id) == (2026, 11, "HP-01")
    assert [(line.label, line.amount) for line in request.earnings] == [("Basic", Decimal("25000.5"))]
    assert request.paid_days == Decimal("29.5")
    assert request.pay_date.isoformat() == "2026-12-01"
    assert request.signatory_name == "A"
