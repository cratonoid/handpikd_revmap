# Tells people about leave requests: on the notification bell (which also
# buzzes the phone of anyone addressed directly, see services/notifications.py)
# and by email through the company's Titan mailbox.
#
# Everything here is best effort and runs after the request has been saved:
# failing to tell someone must never fail the apply/approve that already
# happened. Emails go out in the background, one message per recipient, and
# are skipped quietly when SMTP isn't configured.
import asyncio
import html
import logging

from app.models import LeaveRequest, Section
from app.services import email_sender
from app.services.email_render import build_html_document
from app.services.notifications import notify

logger = logging.getLogger(__name__)

LEAVE_PAGE_PATH = "/admin/leave"
LEAVE_PAGE_URL = f"https://handpikd.co{LEAVE_PAGE_PATH}"

_running_tasks: set[asyncio.Task] = set()


def leave_type_label(leave: LeaveRequest) -> str:
    """"Casual leave", "Sick leave", "Work from home"."""
    if leave.leave_type.value == "work_from_home":
        return "Work from home"
    return f"{leave.leave_type.value.capitalize()} leave"


def describe_dates(leave: LeaveRequest) -> str:
    start = leave.start_date.strftime("%d %b %Y")
    if leave.start_date.date() == leave.end_date.date():
        return f"{start} (half day)" if leave.half_day else start
    return f"{start} to {leave.end_date.strftime('%d %b %Y')}"


def _paragraphs(*lines: str) -> str:
    return "".join(f"<p>{html.escape(line)}</p>" for line in lines if line)


async def _send(to_name: str, to_email: str, subject: str, lines: list[str]) -> None:
    body = _paragraphs(*lines) + f'<p><a href="{LEAVE_PAGE_URL}">Open Leave in Handpikd</a></p>'
    message = email_sender.build_message(
        to_name=to_name,
        to_email=to_email,
        subject=subject,
        html_document=build_html_document(body, "", None),
        attachments=[],
    )
    try:
        await asyncio.to_thread(email_sender.send_one, message)
    except Exception:  # noqa: BLE001 - a lost notice must not surface anywhere
        logger.warning("couldn't send leave email %r", subject, exc_info=True)


def _email_in_background(recipients: list[tuple[str, str]], subject: str, lines: list[str]) -> None:
    if not email_sender.is_configured():
        return
    for name, mail in recipients:
        if not mail or "@" not in mail:
            continue
        task = asyncio.create_task(_send(name, mail, subject, lines))
        _running_tasks.add(task)
        task.add_done_callback(_running_tasks.discard)


async def leave_requested(leave: LeaveRequest, applicant_name: str, approvers: list[tuple[str, str]]) -> None:
    title = f"{applicant_name} applied for leave"
    body = f"{leave_type_label(leave)}, {describe_dates(leave)}"
    # Section-wide: every approver sees it on their bell.
    await notify("leave.requested", title, Section.leave, body=body, link=LEAVE_PAGE_PATH)
    _email_in_background(
        approvers,
        f"Leave request: {applicant_name}, {describe_dates(leave)}",
        [
            f"{applicant_name} has applied for {leave_type_label(leave).lower()}: {describe_dates(leave)}.",
            f"Reason: {leave.reason}" if leave.reason else "",
            "It's waiting for approval.",
        ],
    )


async def leave_decided(leave: LeaveRequest, applicant: tuple[str, str], approved: bool) -> None:
    verdict = "approved" if approved else "rejected"
    title = f"Your leave was {verdict}"
    body = f"{leave_type_label(leave)}, {describe_dates(leave)}"
    await notify(
        f"leave.{verdict}",
        title,
        Section.leave,
        body=body,
        link=LEAVE_PAGE_PATH,
        recipient_user_id=leave.user_id,
    )
    _email_in_background(
        [applicant],
        f"Leave {verdict}: {describe_dates(leave)}",
        [
            f"Hi {applicant[0].split()[0] if applicant[0].split() else applicant[0]},",
            f"Your {leave_type_label(leave).lower()} request for {describe_dates(leave)} was {verdict}"
            + (f" by {leave.decided_by}." if leave.decided_by else "."),
            f"Note: {leave.decision_note}" if leave.decision_note else "",
        ],
    )


async def approved_leave_cancelled(leave: LeaveRequest, applicant_name: str, approvers: list[tuple[str, str]]) -> None:
    title = f"{applicant_name} cancelled approved leave"
    body = f"{leave_type_label(leave)}, {describe_dates(leave)}"
    await notify("leave.cancelled", title, Section.leave, body=body, link=LEAVE_PAGE_PATH)
    _email_in_background(
        approvers,
        f"Leave cancelled: {applicant_name}, {describe_dates(leave)}",
        [f"{applicant_name} has cancelled their approved leave for {describe_dates(leave)}."],
    )
