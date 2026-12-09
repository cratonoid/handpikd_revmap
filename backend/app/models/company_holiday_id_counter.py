# Schema for the #company_holiday_id_counter collection.
from beanie import Document


class CompanyHolidayIdCounter(Document):
    id: int
    next_company_holiday_id: int

    class Settings:
        name = "company_holiday_id_counter"
