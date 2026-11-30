# Request bodies for the Payslips tab (routes/payslips.py).
import re
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class PayslipLineItem(BaseModel):
    label: str = ""
    amount: Decimal = Decimal("0")


class PayslipRequest(BaseModel):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)

    employee_name: str
    employee_email: str = ""
    employee_id: str = ""
    designation: str = ""
    department: str = ""
    date_of_joining: date | None = None
    pan: str = ""
    bank_account: str = ""

    working_days: Decimal | None = Field(default=None, ge=0, le=31)
    paid_days: Decimal | None = Field(default=None, ge=0, le=31)
    pay_date: date | None = None
    payment_mode: str = ""

    earnings: list[PayslipLineItem] = Field(max_length=30)
    deductions: list[PayslipLineItem] = Field(default=[], max_length=30)
    note: str = ""

    signatory_name: str = ""
    signatory_designation: str = ""
    include_signature: bool = False

    @field_validator("employee_name")
    @classmethod
    def _name_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value.strip()


class SendPayslipRequest(PayslipRequest):
    # Plain text; a blank line starts a new paragraph. Blank uses the default
    # "please find attached" message.
    message: str = ""
    include_email_signature: bool = True

    @field_validator("employee_email")
    @classmethod
    def _valid_email(cls, value: str) -> str:
        value = value.strip()
        if not _EMAIL_RE.match(value):
            raise ValueError("enter the employee's email address")
        return value


class SendPayslipResponse(BaseModel):
    message: str
    saved_to_sent: bool
