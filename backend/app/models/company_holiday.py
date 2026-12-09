# Schema for the #company_holiday collection: a day the whole company is off,
# marked by an Administrator on the Leave page (routes/leave.py). Shown to
# everyone on the team calendar, and not counted as a leave day when someone's
# leave spans it. Not to be confused with HolidayEvent, the free-text gifting
# "occasion calendar" in the Information section.
#
# `date` is midnight (Mongo has no plain date type), one holiday per date.
from datetime import datetime

from beanie import Document


class CompanyHoliday(Document):
    id: int
    date: datetime
    name: str
    created_by: str = ""
    created_at: datetime

    class Settings:
        name = "company_holiday"
