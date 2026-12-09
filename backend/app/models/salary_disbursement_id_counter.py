# Schema for the #salary_disbursement_id_counter collection.
from beanie import Document


class SalaryDisbursementIdCounter(Document):
    id: int
    next_salary_disbursement_id: int

    class Settings:
        name = "salary_disbursement_id_counter"
