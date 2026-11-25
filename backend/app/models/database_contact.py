# Schema for the #database_contacts collection: the admin's /admin/database
# address book (frontend components/admin/database-page-client.tsx). One
# collection for all three tabs — clients, leads and vendors — told apart by
# `contact_type`, since they share every field bar the three vendor-only
# ones. Deliberately standalone: these rows are not linked to CustomerDetails
# or VendorDetails, which carry billing/GST data this list doesn't need.
from datetime import datetime, timezone
from enum import Enum

from beanie import Document
from pydantic import BaseModel, Field


class ContactType(str, Enum):
    client = "client"
    lead = "lead"
    vendor = "vendor"


class LeadStatus(str, Enum):
    new = "new"
    sent = "sent"


# Lead-only "SD Status" column in the Leads table. Unlike lead_status it has
# no default: a lead has none until one is picked. Used to also have "sdid"
# and "sdld" (folded into sdi / sdl by scripts/migrate_sd_status_to_sdi_sdl.py).
class SdStatus(str, Enum):
    sdi = "sdi"
    sdl = "sdl"


class LeadSource(str, Enum):
    # Where a lead came from. Leads that predate this field were set to
    # cold_call by scripts/migrate_lead_source_cold_call.py. Anything but a
    # cold call reads as Warm from the moment the lead is added (see
    # warm_by_source in services/campaign_leads.py).
    cold_call = "cold_call"
    referral = "referral"
    maps = "maps"
    website = "website"
    social_media = "social_media"
    other = "other"


class OutreachChannel(str, Enum):
    whatsapp = "whatsapp"
    mail = "mail"


class VendorPerson(BaseModel):
    # One more person to talk to at a vendor company, beyond the row's own
    # phone and email (its main contact). Only `name` is required.
    name: str
    role: str | None = None
    phone: str | None = None
    email: str | None = None


class DatabaseContact(Document):
    id: int
    contact_type: ContactType
    name: str
    phone: str
    # Optional — plenty of leads only ever hand over a phone number.
    email: str | None = None
    # Vendor-only; always None on client and lead rows (see _apply_fields in
    # routes/database_contacts.py).
    vendor_type: str | None = None
    description: str | None = None
    location: str | None = None
    # Vendor-only: other people at the same company. Empty on client and
    # lead rows, and on vendors saved before this existed.
    vendor_contacts: list[VendorPerson] = []
    # Lead-only, like lead_status: the person to talk to at the company in
    # `name`. Optional.
    contact_person: str | None = None
    # Lead-only, optional: the contact person's role or designation at the
    # company ("Marketing Head"). None on client and vendor rows.
    contact_role: str | None = None
    # Lead-only; always None on client and vendor rows. Leads saved before
    # this field existed have no value stored and read back as "new" (see
    # _to_item in routes/database_contacts.py).
    lead_status: LeadStatus | None = None
    # Lead-only, optional: the "SD Status" dropdown. None on client and
    # vendor rows, and on leads that haven't been given one.
    sd_status: SdStatus | None = None
    source: LeadSource | None = None  # Lead-only.
    # Lead-only: the channels we have this lead's details for — the
    # "Data present" tick boxes in the Leads table. Ticked by hand. Empty on
    # client and vendor rows.
    outreach_channels: list[OutreachChannel] = []
    # Lead-only: the channels this lead has actually been sent something on —
    # the "Sent status" tick boxes. Ticked by hand, except that emailing a
    # lead from the app ticks "mail" itself (see services/email_sender.py).
    # Empty on client and vendor rows.
    sent_channels: list[OutreachChannel] = []
    # Set when an email the app sent to `email` bounced (see
    # services/email_bounces.py), so the address can be flagged and left out
    # of bulk sends. Cleared whenever the email address is edited.
    email_bounced_at: datetime | None = None
    email_bounce_reason: str | None = None
    # Stamped server-side on insert.
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    class Settings:
        name = "database_contacts"
