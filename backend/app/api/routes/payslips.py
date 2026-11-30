# Payslips: the Administrator-only tab of /admin/emails. An admin fills in a
# month's pay for one employee, previews the PDF (services/payslip_pdf.py,
# on the same letterhead as letters) and emails it to them through the
# company's Titan mailbox.
#
# Administrator-only (require_administrator), not a Section a custom role
# can be granted: salaries are visible to whoever can open this, so only the
# role that already sees everything may.
#
# Nothing is stored. The form is the input and the message filed in Titan's
# Sent folder is the record of what went out.
import asyncio
import html

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.api.deps import require_administrator
from app.models import User
from app.schemas.payslips import PayslipRequest, SendPayslipRequest, SendPayslipResponse
from app.services import email_sender, email_signature
from app.services.email_render import build_html_document
from app.services.payslip_pdf import (
    PayslipError,
    PayslipLine,
    build_payslip_html,
    compute_totals,
    file_name,
    period_label,
    render_payslip_pdf,
)
from app.services.personal_details import get_personal_details

router = APIRouter(prefix="/admin/payslips", tags=["payslips"])


def _bad_request(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


async def _build_html(payload: PayslipRequest) -> str:
    try:
        totals = compute_totals(
            [PayslipLine(line.label, line.amount) for line in payload.earnings],
            [PayslipLine(line.label, line.amount) for line in payload.deductions],
        )
    except PayslipError as error:
        raise _bad_request(str(error))

    if payload.working_days is not None and payload.paid_days is not None and payload.paid_days > payload.working_days:
        raise _bad_request("paid days can't be more than working days")

    personal = await get_personal_details()
    return build_payslip_html(
        year=payload.year,
        month=payload.month,
        employee={
            "name": payload.employee_name,
            "employee_id": payload.employee_id,
            "designation": payload.designation,
            "department": payload.department,
            "date_of_joining": payload.date_of_joining.strftime("%d %b, %Y") if payload.date_of_joining else "",
            "pan": payload.pan,
            "bank_account": payload.bank_account,
        },
        working_days=payload.working_days,
        paid_days=payload.paid_days,
        pay_date=payload.pay_date,
        payment_mode=payload.payment_mode,
        totals=totals,
        note=payload.note,
        signatory_name=payload.signatory_name,
        signatory_designation=payload.signatory_designation,
        include_signature=payload.include_signature,
        personal=personal,
    )


def default_message(employee_name: str, period: str) -> str:
    first_name = employee_name.split()[0] if employee_name.split() else employee_name
    return (
        f"Dear {first_name},\n\n"
        f"Please find attached your payslip for {period}.\n\n"
        "If anything in it doesn't look right, just reply to this email."
    )


def message_to_html(text: str) -> str:
    # Plain text from the form: a blank line starts a paragraph, a single
    # newline is a line break. Escaped, since it's put into HTML.
    paragraphs = [block.strip() for block in text.replace("\r\n", "\n").split("\n\n") if block.strip()]
    return "".join(f"<p>{html.escape(block).replace(chr(10), '<br>')}</p>" for block in paragraphs)


@router.post("/preview")
async def preview_payslip(
    payload: PayslipRequest,
    _: User | None = Depends(require_administrator),
) -> Response:
    pdf_bytes = await render_payslip_pdf(await _build_html(payload))
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{file_name(payload.employee_name, payload.year, payload.month)}"',
            # Salary details: never kept by a browser or proxy cache.
            "Cache-Control": "no-store",
        },
    )


@router.post("/send", response_model=SendPayslipResponse)
async def send_payslip(
    payload: SendPayslipRequest,
    _: User | None = Depends(require_administrator),
) -> SendPayslipResponse:
    if not email_sender.is_configured():
        raise _bad_request("Email isn't set up yet — add SMTP_USER and SMTP_PASSWORD to the backend .env.")

    pdf_bytes = await render_payslip_pdf(await _build_html(payload))
    period = period_label(payload.year, payload.month)
    signature = await email_signature.load_signature() if payload.include_email_signature else None
    body_text = payload.message.strip() or default_message(payload.employee_name, period)

    message = email_sender.build_message(
        to_name=payload.employee_name,
        to_email=payload.employee_email,
        subject=f"Payslip for {period}",
        html_document=build_html_document(
            message_to_html(body_text),
            signature.html if signature else "",
            signature.inline_logo() if signature else None,
        ),
        attachments=[
            email_sender.OutgoingAttachment(
                filename=file_name(payload.employee_name, payload.year, payload.month),
                content_type="application/pdf",
                data=pdf_bytes,
            )
        ],
        logo=signature.logo if signature else None,
    )

    try:
        saved_to_sent = await asyncio.to_thread(email_sender.send_one, message)
    except Exception as error:  # noqa: BLE001 — reported to the admin as-is
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=email_sender.friendly_error(error))

    return SendPayslipResponse(
        message=f"Payslip for {period} sent to {payload.employee_email}.",
        saved_to_sent=saved_to_sent,
    )
