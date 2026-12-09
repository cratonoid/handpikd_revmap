# Schema for the #employee_id_counter collection.
from beanie import Document


class EmployeeIdCounter(Document):
    id: int
    next_employee_id: int

    class Settings:
        name = "employee_id_counter"
