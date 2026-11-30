# Renders a monthly payslip as a PDF on the company letterhead, for the
# Administrator-only Payslips tab of /admin/emails (routes/payslips.py).
# Same pipeline and letterhead as letter_pdf.py: a Jinja2 template
# (app/templates/payslip.html) rasterized by the shared headless Chromium,
# with the logo, contact block and yellow/black corner accents, so a payslip
# looks like it came from the same desk as a letter or a quotation.
#
# Nothing here is stored: a payslip is built from the form, previewed or
# emailed, and the copy filed in Titan's Sent folder is the record.
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.services.invoice_pdf import _resolve_media_path
from app.services.number_to_words import _integer_to_words
from app.services.pdf_renderer import render_html_to_pdf
from app.services.quotation_pdf import (
    _FOOTER_TEMPLATE,
    _FULL_BLEED_MARGIN,
    _LOGO_DATA_URI,
    _env,
    _file_to_data_uri,
)

_PAISE = Decimal("0.01")


class PayslipError(ValueError):
    """The form's figures don't make a payslip (shown to the admin as-is)."""


@dataclass
class PayslipLine:
    label: str
    amount: Decimal


@dataclass
class PayslipTotals:
    earnings: list[PayslipLine]
    deductions: list[PayslipLine]
    gross: Decimal
    total_deductions: Decimal
    net: Decimal


def _money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(_PAISE, rounding=ROUND_HALF_UP)


def clean_lines(lines: list[PayslipLine], kind: str) -> list[PayslipLine]:
    # The form always offers a few starter rows; one left blank with no
    # amount is simply unused, not an error. An amount with no name is.
    kept: list[PayslipLine] = []
    for line in lines:
        label = line.label.strip()
        amount = _money(line.amount)
        if amount < 0:
            raise PayslipError(f"{kind} amounts can't be negative")
        if not label and amount == 0:
            continue
        if not label:
            raise PayslipError(f"give every {kind.lower()} amount a name")
        kept.append(PayslipLine(label=label, amount=amount))
    return kept


def compute_totals(earnings: list[PayslipLine], deductions: list[PayslipLine]) -> PayslipTotals:
    earnings = clean_lines(earnings, "Earning")
    deductions = clean_lines(deductions, "Deduction")
    if not earnings:
        raise PayslipError("add at least one earning")
    gross = sum((line.amount for line in earnings), Decimal("0"))
    total_deductions = sum((line.amount for line in deductions), Decimal("0"))
    net = gross - total_deductions
    if net < 0:
        raise PayslipError("deductions are more than the gross earnings")
    return PayslipTotals(earnings, deductions, _money(gross), _money(total_deductions), _money(net))


def format_inr(amount: Decimal) -> str:
    """12,34,567.89: Indian digit grouping (lakhs and crores)."""
    amount = _money(amount)
    sign = "-" if amount < 0 else ""
    rupees, paise = f"{abs(amount):.2f}".split(".")
    if len(rupees) > 3:
        head, tail = rupees[:-3], rupees[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        rupees = ",".join(groups) + "," + tail
    return f"{sign}{rupees}.{paise}"


def amount_in_words(amount: Decimal) -> str:
    """'Rupees Ten Thousand Only' / '... and Fifty Paise Only'."""
    amount = _money(amount)
    rupees = int(amount)
    paise = int((amount - rupees) * 100)
    words = f"Rupees {_integer_to_words(rupees).title()}"
    if paise:
        words += f" and {_integer_to_words(paise).title()} Paise"
    return f"{words} Only"


def period_label(year: int, month: int) -> str:
    return f"{calendar.month_name[month]} {year}"


def period_range(year: int, month: int) -> str:
    last_day = calendar.monthrange(year, month)[1]
    name = calendar.month_name[month]
    return f"1 {name} {year} – {last_day} {name} {year}"


def file_name(employee_name: str, year: int, month: int) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", employee_name.lower()).strip("-") or "employee"
    return f"payslip-{slug}-{year}-{month:02d}.pdf"


def _format_days(value: Decimal | None) -> str:
    if value is None:
        return ""
    return f"{value.normalize():f}"


def build_payslip_html(
    *,
    year: int,
    month: int,
    employee: dict[str, str],
    working_days: Decimal | None,
    paid_days: Decimal | None,
    pay_date: date | None,
    payment_mode: str,
    totals: PayslipTotals,
    note: str,
    signatory_name: str,
    signatory_designation: str,
    include_signature: bool,
    personal: dict[str, str],
) -> str:
    signature_data_uri = None
    if include_signature:
        signature_path = _resolve_media_path(personal.get("signature_image", ""))
        if signature_path is not None:
            signature_data_uri = _file_to_data_uri(signature_path)

    # Only the details the admin filled in are printed: a standard payslip
    # has no "Not provided" rows.
    detail_fields = [
        ("Employee Name", employee.get("name", "")),
        ("Employee ID", employee.get("employee_id", "")),
        ("Designation", employee.get("designation", "")),
        ("Department", employee.get("department", "")),
        ("Date of Joining", employee.get("date_of_joining", "")),
        ("PAN", employee.get("pan", "")),
        ("Bank Account", employee.get("bank_account", "")),
        ("Working Days", _format_days(working_days)),
        ("Paid Days", _format_days(paid_days)),
    ]
    details = [(label, value.strip()) for label, value in detail_fields if value and value.strip()]
    detail_rows = [details[index : index + 2] for index in range(0, len(details), 2)]

    # Earnings and deductions side by side, padded to the same length.
    row_count = max(len(totals.earnings), len(totals.deductions), 1)
    pay_rows = []
    for index in range(row_count):
        earning = totals.earnings[index] if index < len(totals.earnings) else None
        deduction = totals.deductions[index] if index < len(totals.deductions) else None
        pay_rows.append(
            {
                "earning_label": earning.label if earning else "",
                "earning_amount": format_inr(earning.amount) if earning else "",
                "deduction_label": deduction.label if deduction else "",
                "deduction_amount": format_inr(deduction.amount) if deduction else "",
            }
        )

    template = _env.get_template("payslip.html")
    return template.render(
        logo_data_uri=_LOGO_DATA_URI,
        company_name=personal.get("company_name") or "Handpikd",
        personal=personal,
        period_label=period_label(year, month),
        period_range=period_range(year, month),
        detail_rows=detail_rows,
        pay_rows=pay_rows,
        gross=format_inr(totals.gross),
        total_deductions=format_inr(totals.total_deductions),
        net=format_inr(totals.net),
        net_in_words=amount_in_words(totals.net),
        pay_date=pay_date.strftime("%d %b, %Y") if pay_date else "",
        payment_mode=payment_mode.strip(),
        note_lines=[line.strip() for line in note.splitlines() if line.strip()],
        signatory_name=signatory_name.strip(),
        signatory_designation=signatory_designation.strip(),
        signature_data_uri=signature_data_uri,
    )


async def render_payslip_pdf(html_content: str) -> bytes:
    return await render_html_to_pdf(html_content, footer_template=_FOOTER_TEMPLATE, margin=_FULL_BLEED_MARGIN)
