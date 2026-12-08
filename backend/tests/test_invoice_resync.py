# Unit tests for re-syncing an ISSUED standard invoice with its sales orders
# after one of them was edited: how such an invoice is spotted
# (issued_invoice_out_of_sync in app/services/invoice_totals.py) and the
# Administrator-only action that brings it back in line under the same
# number (resync_issued_invoice in app/api/routes/invoices.py).
#
# Stubbed rather than queried, like test_invoice_drafts.py: building a real
# Beanie query needs init_beanie against a live Mongo.
import asyncio
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.routes import invoices
from app.models import InvoiceBilling, InvoiceState, InvoiceStatus, InvoiceType, IssuedInvoiceParty
from app.schemas.invoices import ResyncIssuedInvoiceRequest
from app.services.invoice_pdf import InvoiceLineItem
from app.services.invoice_totals import issued_invoice_out_of_sync

_ISSUED_ON = datetime(2026, 11, 2)


def _order(order_id: int, before_tax: float, tax: float) -> SimpleNamespace:
    return SimpleNamespace(
        id=order_id,
        cust_id=3,
        total_amount_before_tax=before_tax,
        total_tax_amount=tax,
        total_amount_after_tax=round(before_tax + tax, 2),
    )


def _invoice(state=InvoiceState.issued, **overrides) -> SimpleNamespace:
    fields = dict(
        id=7,
        invoice_no=40,
        invoice_fy_start_year=2026,
        date=_ISSUED_ON,
        type=InvoiceType.standard,
        state=state,
        is_deleted=False,
        status=InvoiceStatus.unpaid,
        billing=InvoiceBilling.full,
        partial_percent=None,
        partial_amount=None,
        sales_ids=[1],
        total_amount_before_tax=1000.0,
        total_tax_amount=180.0,
        total_amount_after_tax=1180.0,
        issued_lines=None,
        issued_party=None,
    )
    fields.update(overrides)
    return SimpleNamespace(**fields)


# --- spotting an issued invoice its orders have moved away from -----------------


def test_an_issued_invoice_matching_its_order_is_in_sync():
    invoice = _invoice()
    assert not issued_invoice_out_of_sync(invoice, {1: _order(1, 1000.0, 180.0)}, [invoice])


def test_an_issued_invoice_whose_order_was_edited_is_out_of_sync():
    invoice = _invoice()
    assert issued_invoice_out_of_sync(invoice, {1: _order(1, 1200.0, 216.0)}, [invoice])


def test_drafts_cancelled_and_proforma_invoices_are_never_out_of_sync():
    changed = {1: _order(1, 1200.0, 216.0)}
    for invoice in (
        _invoice(state=InvoiceState.draft),
        _invoice(is_deleted=True),
        _invoice(type=InvoiceType.proforma),
    ):
        assert not issued_invoice_out_of_sync(invoice, changed, [invoice])


def test_an_invoice_whose_orders_went_missing_is_left_alone():
    invoice = _invoice(sales_ids=[1, 2])
    assert not issued_invoice_out_of_sync(invoice, {1: _order(1, 1200.0, 216.0)}, [invoice])


def test_a_full_invoice_is_compared_with_what_its_partials_left():
    partial = _invoice(
        id=8, billing=InvoiceBilling.partial, partial_percent=50.0,
        total_amount_before_tax=500.0, total_tax_amount=90.0, total_amount_after_tax=590.0,
    )
    full = _invoice(total_amount_before_tax=500.0, total_tax_amount=90.0, total_amount_after_tax=590.0)
    orders = {1: _order(1, 1000.0, 180.0)}
    assert not issued_invoice_out_of_sync(full, orders, [partial, full])


# --- the re-sync itself ---------------------------------------------------------


class _StubInvoice(SimpleNamespace):
    async def save(self) -> None:
        self.saves = getattr(self, "saves", 0) + 1


@pytest.fixture
def stub(monkeypatch):
    holder: dict = {}

    class _Invoices:
        @classmethod
        async def get(cls, _id):
            return holder.get("invoice")

    async def _orders(_ids):
        return [holder["order"]]

    async def _nothing(*_args, **_kwargs):
        return None

    async def _no_partials(*_args, **_kwargs):
        return []

    async def _tax_context(_cust_id):
        return "ctx"

    def _apply_tax_context(invoice, _context, total_tax):
        invoice.total_igst_amount = total_tax

    async def _content(_invoice, _orders):
        line = InvoiceLineItem(product_name="Hamper", hsn_code="", quantity=2, rate=600.0, discount=0.0,
                               taxable_value=1200.0, tax_perc=18.0, tax_amount=216.0, total=1416.0)
        return [line], IssuedInvoiceParty(name="Acme")

    monkeypatch.setattr(invoices, "InvoiceDetails", _Invoices)
    monkeypatch.setattr(invoices, "_get_sales_orders_or_404", _orders)
    monkeypatch.setattr(invoices, "_check_not_cancelled", _nothing)
    monkeypatch.setattr(invoices, "_check_billing_room", _no_partials)
    monkeypatch.setattr(invoices, "_tax_context_for_customer", _tax_context)
    monkeypatch.setattr(invoices, "_apply_tax_context", _apply_tax_context)
    monkeypatch.setattr(invoices, "live_standard_invoice_content", _content)
    monkeypatch.setattr(invoices, "_retotal_full_beside", _nothing)

    def _make(**overrides):
        fields = vars(_invoice(**overrides))
        holder["invoice"] = _StubInvoice(**fields)
        holder["order"] = _order(1, 1200.0, 216.0)
        return holder["invoice"]

    return _make


def _resync():
    return asyncio.run(invoices.resync_issued_invoice(ResyncIssuedInvoiceRequest(id=7), None))


def test_resync_restates_the_issued_invoice_under_the_same_number(stub):
    invoice = stub()

    response = _resync()

    assert (invoice.total_amount_before_tax, invoice.total_tax_amount, invoice.total_amount_after_tax) == (
        1200.0,
        216.0,
        1416.0,
    )
    assert invoice.invoice_no == 40
    assert invoice.date == _ISSUED_ON
    assert invoice.state == InvoiceState.issued
    assert invoice.issued_lines[0].product_name == "Hamper"
    assert invoice.issued_party.name == "Acme"
    assert invoice.saves == 1
    assert response.totals_changed is True
    assert response.invoice_no_display == "H/26-27/40"


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        (dict(status=InvoiceStatus.paid), 409),
        (dict(is_deleted=True), 409),
        (dict(state=InvoiceState.draft, invoice_no=None, invoice_fy_start_year=None), 409),
        (dict(type=InvoiceType.proforma), 404),
    ],
)
def test_resync_refuses_what_it_must_not_touch(stub, overrides, code):
    invoice = stub(**overrides)

    with pytest.raises(HTTPException) as error:
        _resync()

    assert error.value.status_code == code
    assert getattr(invoice, "saves", 0) == 0
