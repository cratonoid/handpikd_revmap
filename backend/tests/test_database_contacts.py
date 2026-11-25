# Unit tests for the field-cleaning helpers in
# app/api/routes/database_contacts.py (the /admin/database address book).
# Pure, so no Mongo connection is needed.
import pytest
from fastapi import HTTPException

from app.api.routes.database_contacts import _clean_email, _clean_vendor_contacts, _optional, _required
from app.models.database_contact import VendorPerson


def test_required_strips_and_rejects_blank():
    assert _required("  Acme  ", "name") == "Acme"
    with pytest.raises(HTTPException) as caught:
        _required("   ", "phone number")
    assert caught.value.status_code == 400
    assert caught.value.detail == "phone number is required"


def test_optional_treats_blank_as_missing():
    assert _optional(None) is None
    assert _optional("") is None
    assert _optional("   ") is None
    assert _optional(" Kota ") == "Kota"


def test_email_is_optional():
    assert _clean_email(None) is None
    assert _clean_email("  ") is None
    assert _clean_email(" a@b.co ") == "a@b.co"


@pytest.mark.parametrize("bad", ["not-an-email", "a b@c.co"])
def test_email_rejects_obvious_typos(bad):
    with pytest.raises(HTTPException) as caught:
        _clean_email(bad)
    assert caught.value.status_code == 400


def test_vendor_contacts_are_trimmed_and_blank_rows_dropped():
    people = _clean_vendor_contacts(
        [
            VendorPerson(name=" Anil ", role=" Accounts ", phone=" 98200 00000 ", email=""),
            VendorPerson(name="  ", role="", phone=None, email=None),
        ]
    )
    assert people == [VendorPerson(name="Anil", role="Accounts", phone="98200 00000", email=None)]
    assert _clean_vendor_contacts(None) == []


def test_a_vendor_contact_with_details_needs_a_name():
    with pytest.raises(HTTPException) as caught:
        _clean_vendor_contacts([VendorPerson(name="", phone="98200 00000")])
    assert caught.value.detail == "each vendor contact needs a name"


def test_a_vendor_contact_email_is_checked():
    with pytest.raises(HTTPException):
        _clean_vendor_contacts([VendorPerson(name="Anil", email="anil-at-acme")])
