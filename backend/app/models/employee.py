# Schema for the #employee collection: someone the company pays, on the
# Employees tab of Accounts (routes/employees.py). Administrator-only, since
# it holds salaries and bank details.
#
# Separate from team logins (User) on purpose: not everyone paid has a login.
# `user_id` links the two when they do.
#
# `earnings` and `deductions` are the usual monthly pay lines ("Basic",
# "HRA", "Professional tax"…). A month's disbursement starts from them and
# can be changed for that month alone (SalaryDisbursement keeps its own copy).
from datetime import datetime

from beanie import Document
from pydantic import BaseModel


class PayLine(BaseModel):
    label: str
    amount: float


class Employee(Document):
    id: int
    name: str
    mail: str = ""
    employee_code: str = ""  # the company's own staff number, if any
    designation: str = ""
    department: str = ""
    date_of_joining: datetime | None = None  # midnight
    pan: str = ""
    bank_account: str = ""
    user_id: int | None = None  # FK -> User.id, when they have a team login
    earnings: list[PayLine] = []
    deductions: list[PayLine] = []
    # Someone who has left: kept for their past payslips, hidden by default.
    is_active: bool = True
    created_at: datetime

    class Settings:
        name = "employee"
