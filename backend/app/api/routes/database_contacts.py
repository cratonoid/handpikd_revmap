# Database module: endpoints for the admin's /admin/database address book
# (frontend components/admin/database-page-client.tsx) — three tabs of
# clients, leads and vendors, each a name, phone and optional email, with
# vendors also carrying a type, description and location, and leads an
# optional contact person and their role, a status (new / sent), an optional SD status
# (SDI / SDL), the channels (WhatsApp /
# mail) we have their details for, and the channels they've been sent on. Restricted to
# admins (bypassed entirely when settings.auth_enabled is False, matching
# require_staff in api/deps.py).
#
# Leads now belong to campaigns (routes/campaigns.py), which keep their own
# Status, SD Status and Sent status per lead; the lead_status, sd_status and
# sent_channels stored here are what the leads had before that, kept as the
# record of past outreach. Each lead reads back as Cold or Warm: Warm once
# every Data present channel is ticked in its Sent status in some campaign
# (see services/campaign_leads.py). Changing Data present re-runs each
# campaign's Sent / Unsent rule for the lead. Every lead is in every campaign. A
# campaign's page adds and edits leads through these same endpoints, so a
# team account with Campaigns but not Database may do that much: add a
# lead, and edit a lead.
#
# Same add / update-or-delete shape as routes/expenses.py.
from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_allowed_sections, require_section
from app.models import (
    CampaignLead,
    ContactType,
    DatabaseContact,
    DatabaseContactIdCounter,
    LeadStatus,
    OutreachChannel,
    SdStatus,
    Section,
    User,
    VendorPerson,
)
from app.schemas.database_contacts import (
    AddContactRequest,
    AddContactResponse,
    ContactItem,
    UpdateContactRequest,
    UpdateContactResponse,
)
from app.services import campaign_leads
from app.services.counters import get_next_id

router = APIRouter(prefix="/admin/database", tags=["database"])

_VENDOR_ONLY_FIELDS = ("vendor_type", "description", "location")


def _to_item(contact: DatabaseContact, warm: bool = False) -> ContactItem:
    is_lead = contact.contact_type == ContactType.lead
    return ContactItem(
        contact_id=contact.id,
        contact_type=contact.contact_type,
        name=contact.name,
        email=contact.email,
        phone=contact.phone,
        vendor_type=contact.vendor_type,
        description=contact.description,
        location=contact.location,
        vendor_contacts=contact.vendor_contacts if contact.contact_type == ContactType.vendor else [],
        contact_person=contact.contact_person,
        contact_role=contact.contact_role if contact.contact_type == ContactType.lead else None,
        lead_status=(contact.lead_status or LeadStatus.new) if contact.contact_type == ContactType.lead else None,
        temperature=("warm" if warm else "cold") if is_lead else None,
        sd_status=contact.sd_status if contact.contact_type == ContactType.lead else None,
        source=contact.source if is_lead else None,
        outreach_channels=_ordered_channels(contact.outreach_channels) if contact.contact_type == ContactType.lead else [],
        sent_channels=_ordered_channels(contact.sent_channels) if contact.contact_type == ContactType.lead else [],
        email_bounce_reason=contact.email_bounce_reason if contact.email_bounced_at else None,
        created_at=contact.created_at,
    )


def _ordered_channels(channels: list[OutreachChannel] | None) -> list[OutreachChannel]:
    # Deduplicated and in the enum's order, however the request listed them,
    # so the stored list compares cleanly and always reads WhatsApp, mail.
    chosen = set(channels or [])
    return [channel for channel in OutreachChannel if channel in chosen]


def _required(value: str, field: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"{field} is required")
    return cleaned


def _optional(value: str | None) -> str | None:
    # Blank and missing are the same thing here: "" is how the edit form
    # clears a field, and it's stored as None so the row reads as empty.
    if value is None:
        return None
    return value.strip() or None


async def _has_database_section(user: User | None) -> bool:
    if user is None:
        return True
    allowed = await get_allowed_sections(user)
    return allowed is None or Section.database in allowed


def _forbidden(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


MAX_VENDOR_CONTACTS = 50


def _clean_vendor_contacts(people: list[VendorPerson] | None) -> list[VendorPerson]:
    # Rows left entirely blank in the form are dropped; one with details but
    # no name is a mistake worth flagging.
    cleaned = []
    for person in people or []:
        role, phone = _optional(person.role), _optional(person.phone)
        email = _clean_email(person.email)
        name = _optional(person.name)
        if name is None:
            if role or phone or email:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="each vendor contact needs a name")
            continue
        cleaned.append(VendorPerson(name=name, role=role, phone=phone, email=email))
    if len(cleaned) > MAX_VENDOR_CONTACTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"a vendor can have at most {MAX_VENDOR_CONTACTS} contacts"
        )
    return cleaned


def _clean_email(value: str | None) -> str | None:
    email = _optional(value)
    if email is not None and ("@" not in email or " " in email):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="email address is not valid")
    return email


@router.get("/get_contacts", response_model=list[ContactItem])
async def get_contacts(
    contact_type: ContactType | None = None,
    # Campaigns list the whole address book too (routes/campaigns.py).
    _: User | None = Depends(require_section(Section.database, Section.campaigns)),
) -> list[ContactItem]:
    # One tab at a time when `contact_type` is given, everything otherwise.
    # Newest first, the same rule lib/row-order.ts applies to every list.
    query = DatabaseContact.find_all() if contact_type is None else DatabaseContact.find(
        DatabaseContact.contact_type == contact_type
    )
    contacts = await query.sort(-DatabaseContact.id).to_list()
    warm = await campaign_leads.warm_contact_ids() if any(c.contact_type == ContactType.lead for c in contacts) else set()
    return [_to_item(contact, contact.id in warm) for contact in contacts]


@router.post("/add_contact", response_model=AddContactResponse)
async def add_contact(
    payload: AddContactRequest,
    current_user: User | None = Depends(require_section(Section.database, Section.campaigns)),
) -> AddContactResponse:
    is_vendor = payload.contact_type == ContactType.vendor
    is_lead = payload.contact_type == ContactType.lead
    if not is_lead and not await _has_database_section(current_user):
        raise _forbidden("only the Database page can add clients and vendors")
    contact = DatabaseContact(
        id=0,
        contact_type=payload.contact_type,
        name=_required(payload.name, "name"),
        phone=_required(payload.phone, "phone number"),
        email=_clean_email(payload.email),
        vendor_type=_optional(payload.vendor_type) if is_vendor else None,
        description=_optional(payload.description) if is_vendor else None,
        location=_optional(payload.location) if is_vendor else None,
        vendor_contacts=_clean_vendor_contacts(payload.vendor_contacts) if is_vendor else [],
        contact_person=_optional(payload.contact_person) if is_lead else None,
        contact_role=_optional(payload.contact_role) if is_lead else None,
        lead_status=(payload.lead_status or LeadStatus.new) if is_lead else None,
        sd_status=(payload.sd_status or None) if is_lead else None,
        source=payload.source if is_lead else None,
        outreach_channels=_ordered_channels(payload.outreach_channels) if is_lead else [],
        sent_channels=_ordered_channels(payload.sent_channels) if is_lead else [],
    )
    # Id taken only once the payload has validated, so a rejected request
    # doesn't burn a number.
    contact.id = await get_next_id(DatabaseContactIdCounter, "next_database_contact_id", DatabaseContact)
    await contact.insert()

    return AddContactResponse(
        message="contact added successfully",
        contact=_to_item(contact, campaign_leads.warm_by_source(contact.source)),
    )


@router.post("/update_contact", response_model=UpdateContactResponse)
async def update_contact(
    payload: UpdateContactRequest,
    current_user: User | None = Depends(require_section(Section.database, Section.campaigns)),
) -> UpdateContactResponse:
    contact = await DatabaseContact.get(payload.contact_id)
    if contact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="contact not found")
    if not await _has_database_section(current_user) and (payload.delete or contact.contact_type != ContactType.lead):
        raise _forbidden("only the Database page can delete contacts or edit clients and vendors")

    if payload.delete:
        await CampaignLead.find({"contact_id": contact.id}).delete()
        await contact.delete()
        return UpdateContactResponse(message="contact deleted successfully")

    changed = False
    if payload.name is not None:
        contact.name = _required(payload.name, "name")
        changed = True
    if payload.phone is not None:
        contact.phone = _required(payload.phone, "phone number")
        changed = True
    if payload.email is not None:
        new_email = _clean_email(payload.email)
        if (new_email or "").lower() != (contact.email or "").lower():
            # A corrected address hasn't bounced; drop the old warning.
            contact.email_bounced_at = None
            contact.email_bounce_reason = None
        contact.email = new_email
        changed = True
    if contact.contact_type == ContactType.vendor:
        for field in _VENDOR_ONLY_FIELDS:
            value = getattr(payload, field)
            if value is not None:
                setattr(contact, field, _optional(value))
                changed = True
        if payload.vendor_contacts is not None:
            contact.vendor_contacts = _clean_vendor_contacts(payload.vendor_contacts)
            changed = True
    if contact.contact_type == ContactType.lead:
        if payload.contact_person is not None:
            contact.contact_person = _optional(payload.contact_person)
            changed = True
        if payload.contact_role is not None:
            contact.contact_role = _optional(payload.contact_role)
            changed = True
        if payload.lead_status is not None:
            contact.lead_status = payload.lead_status
            changed = True
        if payload.sd_status is not None:
            contact.sd_status = SdStatus(payload.sd_status) if payload.sd_status else None
            changed = True
        if payload.source is not None:
            contact.source = payload.source
            changed = True
        if payload.outreach_channels is not None:
            contact.outreach_channels = _ordered_channels(payload.outreach_channels)
            changed = True
        if payload.sent_channels is not None:
            contact.sent_channels = _ordered_channels(payload.sent_channels)
            changed = True

    if not changed:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="no changes specified")

    await contact.save()
    if payload.outreach_channels is not None and contact.contact_type == ContactType.lead:
        await campaign_leads.reapply_rule_for(contact)
    warm = await campaign_leads.is_warm(contact)
    return UpdateContactResponse(message="contact updated successfully", contact=_to_item(contact, warm))
