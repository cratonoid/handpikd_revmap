# Accounts → Employees: who the company pays, each month's salary
# disbursement, and that month's payslip (preview, or email to them).
#
# Administrator-only (require_administrator), like the Payslips tab of
# Emails: salaries and bank details are visible to whoever can open this.
#
# A disbursement keeps its own copy of the pay lines (see
# models/salary_disbursement.py), so its payslip can be rebuilt exactly as
# it was whenever it's previewed or re-sent. The PDF and email reuse
# routes/payslips.py.
import asyncio
import logging
from datetime import date, datetime, time, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.api.deps import require_administrator
from app.api.routes import payslips
from app.models import (
    Employee,
    EmployeeIdCounter,
    PayLine,
    SalaryDisbursement,
    SalaryDisbursementIdCounter,
    User,
    UserRole,
)
from app.schemas.employees import (
    DisbursementIdRequest,
    DisbursementItem,
    DisbursementPayslipRequest,
    EmployeeFields,
    EmployeeItem,
    EmployeesMessageResponse,
    PayLineIn,
    PayLineOut,
    SaveDisbursementRequest,
    SendDisbursementPayslipRequest,
    SetEmployeeActiveRequest,
    UpdateEmployeeRequest,
)
from app.schemas.payslips import PayslipLineItem, PayslipRequest
from app.services import email_sender, email_signature
from app.services.counters import get_next_id
from app.services.email_render import build_html_document
from app.services.payslip_pdf import PayslipError, PayslipLine, compute_totals, file_name, period_label, render_payslip_pdf

router = APIRouter(prefix="/admin/employees", tags=["employees"])
logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _midnight(day: date | None) -> datetime | None:
    return datetime.combine(day, time.min) if day else None


def _bad_request(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def _clean_pay_lines(earnings: list[PayLineIn], deductions: list[PayLineIn], require_earning: bool):
    """Blank rows dropped, amounts rounded to paise; raises 400 on lines that
    don't make sense. Returns (earnings, deductions, totals or None)."""
    if not require_earning and not any(line.label.strip() or line.amount for line in earnings):
        # An employee saved before their salary is known.
        if any(line.label.strip() or line.amount for line in deductions):
            raise _bad_request("add the earnings before the deductions")
        return [], [], None
    try:
        totals = compute_totals(
            [PayslipLine(line.label, line.amount) for line in earnings],
            [PayslipLine(line.label, line.amount) for line in deductions],
        )
    except PayslipError as error:
        raise _bad_request(str(error))
    return (
        [PayLine(label=line.label, amount=float(line.amount)) for line in totals.earnings],
        [PayLine(label=line.label, amount=float(line.amount)) for line in totals.deductions],
        totals,
    )


def _net(earnings: list[PayLine], deductions: list[PayLine]) -> float:
    return round(sum(line.amount for line in earnings) - sum(line.amount for line in deductions), 2)


def _lines_out(lines: list[PayLine]) -> list[PayLineOut]:
    return [PayLineOut(label=line.label, amount=line.amount) for line in lines]


def _employee_item(employee: Employee) -> EmployeeItem:
    return EmployeeItem(
        id=employee.id,
        name=employee.name,
        mail=employee.mail,
        employee_code=employee.employee_code,
        designation=employee.designation,
        department=employee.department,
        date_of_joining=employee.date_of_joining.date() if employee.date_of_joining else None,
        pan=employee.pan,
        bank_account=employee.bank_account,
        user_id=employee.user_id,
        earnings=_lines_out(employee.earnings),
        deductions=_lines_out(employee.deductions),
        net_pay=_net(employee.earnings, employee.deductions),
        is_active=employee.is_active,
    )


def _disbursement_item(record: SalaryDisbursement, employee_name: str) -> DisbursementItem:
    gross = round(sum(line.amount for line in record.earnings), 2)
    total_deductions = round(sum(line.amount for line in record.deductions), 2)
    return DisbursementItem(
        id=record.id,
        employee_id=record.employee_id,
        employee_name=employee_name,
        year=record.year,
        month=record.month,
        earnings=_lines_out(record.earnings),
        deductions=_lines_out(record.deductions),
        gross=gross,
        total_deductions=total_deductions,
        net_pay=record.net_pay,
        working_days=record.working_days,
        paid_days=record.paid_days,
        paid_on=record.paid_on.date() if record.paid_on else None,
        payment_mode=record.payment_mode,
        reference=record.reference,
        note=record.note,
        payslip_sent_at=record.payslip_sent_at,
        payslip_sent_to=record.payslip_sent_to,
    )


async def _employee_or_404(employee_id: int) -> Employee:
    employee = await Employee.get(employee_id)
    if employee is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="employee not found")
    return employee


async def _disbursement_or_404(disbursement_id: int) -> SalaryDisbursement:
    record = await SalaryDisbursement.get(disbursement_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="salary record not found")
    return record


async def _check_user_link(user_id: int | None, employee_id: int | None) -> None:
    if user_id is None:
        return
    user = await User.get(user_id)
    if user is None or user.role != UserRole.admin:
        raise _bad_request("that team login doesn't exist")
    other = await Employee.find_one({"user_id": user_id, "_id": {"$ne": employee_id}})
    if other is not None:
        raise _bad_request(f"that team login is already linked to {other.name}")


def _apply_fields(employee: Employee, payload: EmployeeFields) -> None:
    earnings, deductions, _ = _clean_pay_lines(payload.earnings, payload.deductions, require_earning=False)
    employee.name = payload.name
    employee.mail = payload.mail.strip()
    employee.employee_code = payload.employee_code.strip()
    employee.designation = payload.designation.strip()
    employee.department = payload.department.strip()
    employee.date_of_joining = _midnight(payload.date_of_joining)
    employee.pan = payload.pan.strip().upper()
    employee.bank_account = payload.bank_account.strip()
    employee.user_id = payload.user_id
    employee.earnings = earnings
    employee.deductions = deductions


# ---------------------------------------------------------------------------
# Employees
# ---------------------------------------------------------------------------


@router.get("/list", response_model=list[EmployeeItem])
async def list_employees(_: User | None = Depends(require_administrator)) -> list[EmployeeItem]:
    employees = await Employee.find_all().to_list()
    employees.sort(key=lambda employee: (not employee.is_active, employee.name.lower()))
    return [_employee_item(employee) for employee in employees]


@router.post("/add", response_model=EmployeeItem)
async def add_employee(payload: EmployeeFields, _: User | None = Depends(require_administrator)) -> EmployeeItem:
    await _check_user_link(payload.user_id, None)
    employee = Employee(id=0, name=payload.name, created_at=_now())
    _apply_fields(employee, payload)
    employee.id = await get_next_id(EmployeeIdCounter, "next_employee_id", Employee)
    await employee.insert()
    return _employee_item(employee)


@router.post("/update", response_model=EmployeeItem)
async def update_employee(
    payload: UpdateEmployeeRequest, _: User | None = Depends(require_administrator)
) -> EmployeeItem:
    employee = await _employee_or_404(payload.id)
    await _check_user_link(payload.user_id, employee.id)
    _apply_fields(employee, payload)
    await employee.save()
    return _employee_item(employee)


@router.post("/set_active", response_model=EmployeeItem)
async def set_employee_active(
    payload: SetEmployeeActiveRequest, _: User | None = Depends(require_administrator)
) -> EmployeeItem:
    employee = await _employee_or_404(payload.id)
    employee.is_active = payload.is_active
    await employee.save()
    return _employee_item(employee)


# ---------------------------------------------------------------------------
# Salary disbursements
# ---------------------------------------------------------------------------


@router.get("/disbursements", response_model=list[DisbursementItem])
async def list_disbursements(
    year: int = Query(ge=2000, le=2100),
    employee_id: int | None = None,
    _: User | None = Depends(require_administrator),
) -> list[DisbursementItem]:
    query: dict = {"year": year}
    if employee_id is not None:
        query["employee_id"] = employee_id
    records = await SalaryDisbursement.find(query).to_list()
    names = {employee.id: employee.name for employee in await Employee.find_all().to_list()}
    records.sort(key=lambda record: (-record.month, names.get(record.employee_id, "").lower()))
    return [_disbursement_item(record, names.get(record.employee_id, "(removed)")) for record in records]


@router.post("/disbursements/save", response_model=DisbursementItem)
async def save_disbursement(
    payload: SaveDisbursementRequest, user: User | None = Depends(require_administrator)
) -> DisbursementItem:
    employee = await _employee_or_404(payload.employee_id)
    earnings, deductions, totals = _clean_pay_lines(payload.earnings, payload.deductions, require_earning=True)
    if payload.working_days is not None and payload.paid_days is not None and payload.paid_days > payload.working_days:
        raise _bad_request("paid days can't be more than working days")

    clash = await SalaryDisbursement.find_one(
        {"employee_id": employee.id, "year": payload.year, "month": payload.month, "_id": {"$ne": payload.id}}
    )
    if clash is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{employee.name}'s salary for {period_label(payload.year, payload.month)} is already recorded: edit that one",
        )

    if payload.id is None:
        record = SalaryDisbursement(
            id=await get_next_id(SalaryDisbursementIdCounter, "next_salary_disbursement_id", SalaryDisbursement),
            employee_id=employee.id,
            year=payload.year,
            month=payload.month,
            net_pay=0,
            created_at=_now(),
            created_by=(user.name or user.mail) if user is not None else "",
        )
    else:
        record = await _disbursement_or_404(payload.id)
        if record.employee_id != employee.id:
            raise _bad_request("this salary record belongs to someone else")
        record.year, record.month = payload.year, payload.month

    record.earnings = earnings
    record.deductions = deductions
    record.net_pay = float(totals.net)
    record.working_days = float(payload.working_days) if payload.working_days is not None else None
    record.paid_days = float(payload.paid_days) if payload.paid_days is not None else None
    record.paid_on = _midnight(payload.paid_on)
    record.payment_mode = payload.payment_mode.strip()
    record.reference = payload.reference.strip()
    record.note = payload.note.strip()
    if payload.id is None:
        await record.insert()
    else:
        await record.save()
    return _disbursement_item(record, employee.name)


@router.post("/disbursements/delete", response_model=EmployeesMessageResponse)
async def delete_disbursement(
    payload: DisbursementIdRequest, _: User | None = Depends(require_administrator)
) -> EmployeesMessageResponse:
    record = await _disbursement_or_404(payload.id)
    await record.delete()
    return EmployeesMessageResponse(message=f"Salary record for {period_label(record.year, record.month)} deleted.")


# ---------------------------------------------------------------------------
# Payslips
# ---------------------------------------------------------------------------


def payslip_request(
    employee: Employee, record: SalaryDisbursement, options: DisbursementPayslipRequest
) -> PayslipRequest:
    """The Payslips tab's form, filled from an employee and one month."""
    return PayslipRequest(
        year=record.year,
        month=record.month,
        employee_name=employee.name,
        employee_email=employee.mail,
        employee_id=employee.employee_code,
        designation=employee.designation,
        department=employee.department,
        date_of_joining=employee.date_of_joining.date() if employee.date_of_joining else None,
        pan=employee.pan,
        bank_account=employee.bank_account,
        working_days=Decimal(str(record.working_days)) if record.working_days is not None else None,
        paid_days=Decimal(str(record.paid_days)) if record.paid_days is not None else None,
        pay_date=record.paid_on.date() if record.paid_on else None,
        payment_mode=record.payment_mode,
        earnings=[PayslipLineItem(label=line.label, amount=Decimal(str(line.amount))) for line in record.earnings],
        deductions=[PayslipLineItem(label=line.label, amount=Decimal(str(line.amount))) for line in record.deductions],
        note=record.note,
        signatory_name=options.signatory_name,
        signatory_designation=options.signatory_designation,
        include_signature=options.include_signature,
    )


@router.post("/disbursements/payslip")
async def disbursement_payslip_pdf(
    payload: DisbursementPayslipRequest, _: User | None = Depends(require_administrator)
) -> Response:
    record = await _disbursement_or_404(payload.id)
    employee = await _employee_or_404(record.employee_id)
    pdf_bytes = await render_payslip_pdf(await payslips._build_html(payslip_request(employee, record, payload)))
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{file_name(employee.name, record.year, record.month)}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/disbursements/send_payslip", response_model=EmployeesMessageResponse)
async def send_disbursement_payslip(
    payload: SendDisbursementPayslipRequest, user: User | None = Depends(require_administrator)
) -> EmployeesMessageResponse:
    record = await _disbursement_or_404(payload.id)
    employee = await _employee_or_404(record.employee_id)
    if not employee.mail:
        raise _bad_request(f"add {employee.name}'s email address first")
    if not email_sender.is_configured():
        raise _bad_request("Email isn't set up yet — add SMTP_USER and SMTP_PASSWORD to the backend .env.")

    pdf_bytes = await render_payslip_pdf(await payslips._build_html(payslip_request(employee, record, payload)))
    period = period_label(record.year, record.month)
    signature = await email_signature.load_signature() if payload.include_email_signature else None
    body_text = payload.message.strip() or payslips.default_message(employee.name, period)
    message = email_sender.build_message(
        to_name=employee.name,
        to_email=employee.mail,
        subject=f"Payslip for {period}",
        html_document=build_html_document(
            payslips.message_to_html(body_text),
            signature.html if signature else "",
            signature.inline_logo() if signature else None,
        ),
        attachments=[
            email_sender.OutgoingAttachment(
                filename=file_name(employee.name, record.year, record.month),
                content_type="application/pdf",
                data=pdf_bytes,
            )
        ],
        logo=signature.logo if signature else None,
    )
    try:
        await asyncio.to_thread(email_sender.send_one, message)
    except Exception as error:  # noqa: BLE001 — reported to the admin as-is
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=email_sender.friendly_error(error))

    record.payslip_sent_at = _now()
    record.payslip_sent_to = employee.mail
    await record.save()
    logger.info("payslip %s for employee %s sent to %s", period, employee.id, employee.mail)
    return EmployeesMessageResponse(message=f"Payslip for {period} sent to {employee.mail}.")
