# Schema for the #salary_disbursement collection: one employee's pay for one
# month (routes/employees.py), at most one per employee per month. It keeps
# its own copy of the pay lines, so editing the employee's usual salary later
# never changes a month already paid, and its payslip PDF can be rebuilt
# exactly as sent.
from datetime import datetime

from beanie import Document

from app.models.employee import PayLine


class SalaryDisbursement(Document):
    id: int
    employee_id: int  # FK -> Employee.id
    year: int
    month: int  # 1-12
    earnings: list[PayLine] = []
    deductions: list[PayLine] = []
    net_pay: float  # earnings minus deductions, kept for listing and totals
    working_days: float | None = None
    paid_days: float | None = None
    # When it was paid (midnight), how, and the bank/UPI reference. Blank
    # paid_on means recorded but not paid yet.
    paid_on: datetime | None = None
    payment_mode: str = ""
    reference: str = ""
    note: str = ""  # printed on the payslip
    # The last time its payslip was emailed, and to whom.
    payslip_sent_at: datetime | None = None
    payslip_sent_to: str = ""
    created_at: datetime
    created_by: str = ""

    class Settings:
        name = "salary_disbursement"
