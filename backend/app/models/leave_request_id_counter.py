# Schema for the #leave_request_id_counter collection.
from beanie import Document


class LeaveRequestIdCounter(Document):
    id: int
    next_leave_request_id: int

    class Settings:
        name = "leave_request_id_counter"
