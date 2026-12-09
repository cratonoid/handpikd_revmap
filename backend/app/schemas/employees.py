# Request and response bodies for Accounts → Employees (routes/employees.py).
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator


class PayLineIn(BaseModel):
    label: str = ""
    amount: Decimal = Decimal("0")


class PayLineOut(BaseModel):
    label: str
    amount: float


class EmployeeFields(BaseModel):
    name: str = Field(max_length=120)
    mail: str = Field(default="", max_length=200)
    employee_code: str = Field(default="", max_length=40)
    designation: str = Field(default="", max_length=120)
    department: str = Field(default="", max_length=120)
    date_of_joining: date | None = None
    pan: str = Field(default="", max_length=20)
    bank_account: str = Field(default="", max_length=120)
    user_id: int | None = None
    earnings: list[PayLineIn] = Field(default=[], max_length=30)
    deductions: list[PayLineIn] = Field(default=[], max_length=30)

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("enter the employee's name")
        return value.strip()


class UpdateEmployeeRequest(EmployeeFields):
    id: int


class SetEmployeeActiveRequest(BaseModel):
    id: int
    is_active: bool


class EmployeeItem(BaseModel):
    id: int
    name: str
    mail: str
    employee_code: str
    designation: str
    department: str
    date_of_joining: date | None
    pan: str
    bank_account: str
    user_id: int | None
    earnings: list[PayLineOut]
    deductions: list[PayLineOut]
    # The usual monthly net pay, from the lines above.
    net_pay: float
    is_active: bool


class SaveDisbursementRequest(BaseModel):
    # Set to edit an existing month; left out to record a new one.
    id: int | None = None
    employee_id: int
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)
    earnings: list[PayLineIn] = Field(max_length=30)
    deductions: list[PayLineIn] = Field(default=[], max_length=30)
    working_days: Decimal | None = Field(default=None, ge=0, le=31)
    paid_days: Decimal | None = Field(default=None, ge=0, le=31)
    paid_on: date | None = None
    payment_mode: str = Field(default="", max_length=60)
    reference: str = Field(default="", max_length=120)
    note: str = Field(default="", max_length=1000)


class DisbursementIdRequest(BaseModel):
    id: int


class DisbursementItem(BaseModel):
    id: int
    employee_id: int
    employee_name: str
    year: int
    month: int
    earnings: list[PayLineOut]
    deductions: list[PayLineOut]
    gross: float
    total_deductions: float
    net_pay: float
    working_days: float | None
    paid_days: float | None
    paid_on: date | None
    payment_mode: str
    reference: str
    note: str
    payslip_sent_at: datetime | None
    payslip_sent_to: str


class DisbursementPayslipRequest(BaseModel):
    id: int
    signatory_name: str = ""
    signatory_designation: str = ""
    include_signature: bool = False


class SendDisbursementPayslipRequest(DisbursementPayslipRequest):
    # Blank sends the default "please find attached" message.
    message: str = ""
    include_email_signature: bool = True


class EmployeesMessageResponse(BaseModel):
    message: str
