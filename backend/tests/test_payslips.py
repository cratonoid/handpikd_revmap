# Tests for payslips (app/services/payslip_pdf.py, app/api/routes/payslips.py):
# the figures, how they're printed, the template, and that only the
# Administrator role can reach the routes. No Chromium, Mongo or SMTP: the
# HTML is checked before it would be rasterized.
import asyncio
from decimal import Decimal

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute
from pydantic import ValidationError

from app.api import deps
from app.api.routes import payslips
from app.models import Section
from app.schemas.payslips import SendPayslipRequest
from app.services.payslip_pdf import (
    PayslipError,
    PayslipLine,
    amount_in_words,
    build_payslip_html,
    compute_totals,
    file_name,
    format_inr,
    period_range,
)


def _line(label: str, amount: str) -> PayslipLine:
    return PayslipLine(label, Decimal(amount))


def test_totals_and_net():
    totals = compute_totals(
        [_line("Basic Salary", "10000"), _line("HRA", "2500.50")],
        [_line("Professional Tax", "200")],
    )
    assert totals.gross == Decimal("12500.50")
    assert totals.total_deductions == Decimal("200.00")
    assert totals.net == Decimal("12300.50")


def test_blank_starter_rows_are_dropped():
    totals = compute_totals([_line("Basic Salary", "10000"), _line("", "0")], [_line("  ", "0")])
    assert [line.label for line in totals.earnings] == ["Basic Salary"]
    assert totals.deductions == []


@pytest.mark.parametrize(
    ("earnings", "deductions", "message"),
    [
        ([], [], "at least one earning"),
        ([_line("", "0")], [], "at least one earning"),
        ([_line("", "500")], [], "name"),
        ([_line("Basic", "-1")], [], "negative"),
        ([_line("Basic", "1000")], [_line("TDS", "1500")], "more than the gross"),
    ],
)
def test_bad_figures_are_refused(earnings, deductions, message):
    with pytest.raises(PayslipError, match=message):
        compute_totals(earnings, deductions)


@pytest.mark.parametrize(
    ("amount", "expected"),
    [("0", "0.00"), ("999", "999.00"), ("10000", "10,000.00"), ("125050.5", "1,25,050.50"), ("12345678.9", "1,23,45,678.90")],
)
def test_indian_grouping(amount, expected):
    assert format_inr(Decimal(amount)) == expected


def test_amount_in_words():
    assert amount_in_words(Decimal("10000")) == "Rupees Ten Thousand Only"
    assert amount_in_words(Decimal("10000.50")) == "Rupees Ten Thousand and Fifty Paise Only"


def test_period_and_file_name():
    assert period_range(2026, 2) == "1 February 2026 – 28 February 2026"
    assert period_range(2028, 2) == "1 February 2028 – 29 February 2028"
    assert file_name("Kedar R. Menon", 2026, 11) == "payslip-kedar-r-menon-2026-11.pdf"


def _render(**overrides) -> str:
    arguments = dict(
        year=2026,
        month=11,
        employee={"name": "Kedar R Menon", "designation": "Sales Development Representative", "employee_id": ""},
        working_days=Decimal("30"),
        paid_days=Decimal("29.5"),
        pay_date=None,
        payment_mode="",
        totals=compute_totals([_line("Basic Salary", "10000")], []),
        note="",
        signatory_name="",
        signatory_designation="",
        include_signature=False,
        personal={"company_name": "Handpikd", "name": "Owner", "address": "Bengaluru"},
    )
    arguments.update(overrides)
    return build_payslip_html(**arguments)


def test_template_prints_the_payslip():
    page = _render()
    assert "PAYSLIP" in page
    assert "November 2026" in page
    assert "1 November 2026 – 30 November 2026" in page
    assert "Kedar R Menon" in page
    assert "29.5" in page
    assert "10,000.00" in page
    assert "Rupees Ten Thousand Only" in page
    # Empty details are left out rather than printed as "Not provided".
    assert "Employee ID" not in page
    assert "Payment date" not in page


def test_template_escapes_form_text():
    page = _render(employee={"name": "<script>x</script>"}, note="<b>bonus</b>")
    assert "<script>x</script>" not in page
    assert "&lt;script&gt;" in page
    assert "<b>bonus</b>" not in page


def test_send_requires_a_valid_email():
    base = dict(year=2026, month=11, employee_name="Kedar", earnings=[{"label": "Basic", "amount": "10000"}])
    with pytest.raises(ValidationError):
        SendPayslipRequest(**base, employee_email="not-an-email")
    assert SendPayslipRequest(**base, employee_email=" kedar@example.com ").employee_email == "kedar@example.com"


def test_default_message_and_html():
    text = payslips.default_message("Kedar R Menon", "November 2026")
    assert text.startswith("Dear Kedar,")
    html = payslips.message_to_html("Hi <you>,\n\nLine one\nLine two")
    assert html == "<p>Hi &lt;you&gt;,</p><p>Line one<br>Line two</p>"


def test_every_payslip_route_is_administrator_only():
    routes = [route for route in payslips.router.routes if isinstance(route, APIRoute)]
    assert routes
    for route in routes:
        assert any(dependency.call is deps.require_administrator for dependency in route.dependant.dependencies), route.path


def test_a_role_with_emails_still_cannot_open_payslips(monkeypatch):
    class Role:
        sections = [Section.emails]
        is_system = False

    class StaffUser:
        id = 3
        role = deps.UserRole.admin
        role_ids = [2]
        is_active = True

    async def fake_get(role_id):
        return Role()

    monkeypatch.setattr(deps.Role, "get", fake_get)
    with pytest.raises(HTTPException) as caught:
        asyncio.run(deps.require_administrator(current_user=StaffUser()))
    assert caught.value.status_code == 403
