# Request/response bodies for the database module's endpoints (the admin's
# /admin/database address book of clients, leads and vendors).
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.database_contact import ContactType, VendorPerson, LeadSource, LeadStatus, OutreachChannel, SdStatus


class ContactItem(BaseModel):
    contact_id: int
    contact_type: ContactType
    name: str
    email: str | None
    phone: str
    vendor_type: str | None
    description: str | None
    location: str | None
    # Vendor-only; [] on client and lead rows.
    vendor_contacts: list[VendorPerson] = []
    contact_person: str | None
    contact_role: str | None = None
    lead_status: LeadStatus | None
    # Lead-only: "warm" once the lead has been reached at least once (in
    # any campaign, or before campaigns tracked it), "cold" until then.
    temperature: Literal["cold", "warm"] | None = None
    # Lead-only; None until one is picked.
    sd_status: SdStatus | None = None
    source: LeadSource | None = None  # Lead-only.
    # Lead-only; [] on client and vendor rows.
    outreach_channels: list[OutreachChannel] = []
    sent_channels: list[OutreachChannel] = []
    # Set when the last email the app sent to this address bounced.
    email_bounce_reason: str | None = None
    created_at: datetime


# Email and the three vendor fields are optional; the vendor fields are
# ignored on client and lead rows. `contact_person`, `contact_role` and `lead_status` are
# ignored on anything but a lead; the status defaults to "new".
class AddContactRequest(BaseModel):
    contact_type: ContactType
    name: str = Field(min_length=1)
    phone: str = Field(min_length=1)
    email: str | None = None
    vendor_type: str | None = None
    description: str | None = None
    location: str | None = None
    # Vendor-only. On update, the full list (not a delta); [] removes them all.
    vendor_contacts: list[VendorPerson] | None = None
    contact_person: str | None = None
    contact_role: str | None = None
    lead_status: LeadStatus | None = None
    sd_status: SdStatus | Literal[""] | None = None
    source: LeadSource | None = None  # Lead-only; left out, unchanged.
    outreach_channels: list[OutreachChannel] | None = None
    sent_channels: list[OutreachChannel] | None = None


class AddContactResponse(BaseModel):
    message: str
    contact: ContactItem


# None leaves a field as it is; "" clears an optional one. `delete` on its
# own removes the row — see update_contact in routes/database_contacts.py.
class UpdateContactRequest(BaseModel):
    contact_id: int
    name: str | None = None
    phone: str | None = None
    email: str | None = None
    vendor_type: str | None = None
    description: str | None = None
    location: str | None = None
    # Vendor-only. On update, the full list (not a delta); [] removes them all.
    vendor_contacts: list[VendorPerson] | None = None
    contact_person: str | None = None
    contact_role: str | None = None
    lead_status: LeadStatus | None = None
    # "" clears it, like the optional text fields.
    sd_status: SdStatus | Literal[""] | None = None
    source: LeadSource | None = None  # Lead-only; left out, unchanged.
    # The full set of ticked channels, not a delta; [] unticks both.
    outreach_channels: list[OutreachChannel] | None = None
    sent_channels: list[OutreachChannel] | None = None
    delete: bool = False


class UpdateContactResponse(BaseModel):
    message: str
    contact: ContactItem | None = None
