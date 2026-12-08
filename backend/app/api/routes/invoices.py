# Invoices module: endpoints for raising standard sales invoices against
# existing sales orders, raising proforma invoices by hand (own line items,
# no sales order/quotation involved — same "fill the form, generate a PDF"
# flow as quotations, see routes/quotations.py), viewing/editing/voiding
# both, and generating their PDFs. Restricted to admins (bypassed entirely
# when settings.auth_enabled is False, matching require_staff in
# api/deps.py).
import io
import logging
import zipfile
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timezone

from beanie.operators import In
from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.api.deps import require_administrator, require_section
from app.models import (
    Section,
    CustomerDetails,
    CustomerPocDetails,
    InvoiceDetails,
    NOT_DRAFT,
    InvoiceIdCounter,
    InvoiceState,
    InvoiceStatus,
    InvoiceType,
    IssuedInvoiceLine,
    IssuedInvoiceParty,
    OnlineOrOffline,
    OrderStatusMaster,
    ProductDetails,
    ProductImageDetails,
    ProformaInvoiceNoCounterMaster,
    ProformaInvoiceSummary,
    ProformaInvoiceSummaryIdCounter,
    SalesOrders,
    SalesSummary,
    StandardInvoiceNoCounterMaster,
    User,
)
from app.schemas.invoices import (
    CreateNewInvoiceRequest,
    CreateNewInvoiceResponse,
    CreateNewProformaInvoiceRequest,
    CreateNewProformaInvoiceResponse,
    DeleteDraftInvoiceRequest,
    DeleteDraftInvoiceResponse,
    InvoiceDetailItem,
    IssueInvoiceRequest,
    IssueInvoiceResponse,
    ResyncIssuedInvoiceRequest,
    ResyncIssuedInvoiceResponse,
    UpdateInvoiceDetailsRequest,
    UpdateInvoiceDetailsResponse,
    UpdateInvoiceStatusRequest,
    UpdateInvoiceStatusResponse,
    UpdateProformaInvoiceDetailsRequest,
    UpdateProformaInvoiceDetailsResponse,
)
from app.api.routes.sales_orders import delivery_tax_amount
from app.services.counters import get_next_id, get_next_scoped_id
from app.services.customer_points import sync_invoice_reward, today
from app.services.gst import TaxKind, resolve_state_code, split_tax, state_name_for_code, tax_kind_for
from app.services.invoice_numbering import (
    financial_year_start_year,
    format_sales_invoice_no,
    invoice_no_filename_slug,
)
from app.services.invoice_pdf import InvoiceLineItem, generate_invoice_pdf
from app.services.invoice_totals import (
    billed_totals,
    billing_room_problem,
    is_draft,
    is_partial,
    issued_invoice_out_of_sync,
    order_totals,
    partials_alongside,
)
from app.services.personal_details import get_personal_details
from app.services.proforma_invoice_pdf import ProformaInvoiceLineItem, generate_proforma_invoice_pdf

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["invoices"])


async def _get_sales_orders_or_404(sales_ids: list[int]) -> list[SalesOrders]:
    sales_orders = await SalesOrders.find(In(SalesOrders.id, sales_ids)).to_list()
    orders_by_id = {order.id: order for order in sales_orders}
    missing = [sales_id for sales_id in sales_ids if sales_id not in orders_by_id]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"sales order(s) not found: {missing}"
        )
    # Preserve the caller-supplied order for deterministic totals/line-item ordering.
    return [orders_by_id[sales_id] for sales_id in sales_ids]


def _check_same_customer(sales_orders: list[SalesOrders]) -> None:
    # An invoice shows one customer name/address on its PDF, so every linked
    # sales order must belong to the same customer.
    if len({order.cust_id for order in sales_orders}) > 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="all selected sales orders must belong to the same customer",
        )


# Seeded in _ORDER_STATUS_SEED (core/db.py), looked up by name the same way
# sales_orders.py looks up "New".
_CANCELLED_STATUS_NAME = "Cancelled"


async def _check_not_cancelled(sales_orders: list[SalesOrders]) -> None:
    """Reject a sales order that has been cancelled.

    A cancelled order never went out, so there is nothing to bill. The
    frontend picker already leaves them out (see invoice-form-modal.tsx);
    this covers stale lists and restoring a voided invoice whose order was
    cancelled in the meantime.
    """
    cancelled_status = await OrderStatusMaster.find_one(OrderStatusMaster.status_name == _CANCELLED_STATUS_NAME)
    if cancelled_status is None:
        return
    cancelled = [f"SO-{order.order_no}" for order in sales_orders if order.order_status_id == cancelled_status.id]
    if cancelled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="sales order(s) cancelled: " + ", ".join(cancelled),
        )


async def _live_standard_invoices_on(
    sales_orders: list[SalesOrders], exclude_invoice_id: int | None = None
) -> list[InvoiceDetails]:
    invoices = await InvoiceDetails.find(
        InvoiceDetails.is_deleted == False,
        InvoiceDetails.type == InvoiceType.standard,
        In(InvoiceDetails.sales_ids, [order.id for order in sales_orders]),
    ).to_list()
    return [invoice for invoice in invoices if invoice.id != exclude_invoice_id]


async def _check_billing_room(
    sales_orders: list[SalesOrders],
    invoice: InvoiceDetails,
    exclude_invoice_id: int | None = None,
    draft_partial: bool = False,
) -> list[InvoiceDetails]:
    """Reject an invoice its sales orders have no room left for, and return
    the live partial invoices beside it (for billed_totals).

    The rules themselves are billing_room_problem's. Only live invoices count -
    a voided one has released its share, which is exactly what voiding is for.
    `exclude_invoice_id` lets an invoice pass its own check when it is the one
    being restored (see update_invoice_details).

    The frontend picker hides orders a full invoice already covers too (see
    invoice-form-modal.tsx), but two admins working from stale lists can
    still both pick the same order, so the check has to live here.

    `draft_partial` is set when a draft partial that already exists is being
    edited or issued. A DRAFT balance invoice on exactly its orders doesn't
    count against it then: that draft was raised after it, bills whatever it
    leaves, and is re-totalled to match (_retotal_full_beside). An issued
    balance invoice still does, since its figures are frozen.
    """
    claimed_by = await _live_standard_invoices_on(sales_orders, exclude_invoice_id)
    if draft_partial and is_partial(invoice):
        orders = set(invoice.sales_ids)
        claimed_by = [
            other
            for other in claimed_by
            if is_partial(other) or not is_draft(other) or set(other.sales_ids) != orders
        ]
    partials = partials_alongside(invoice, claimed_by)
    if is_partial(invoice) and billed_totals(invoice, sales_orders, partials)[2] <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="the partial amount must be more than ₹0")

    problem = billing_room_problem(sales_orders, invoice, claimed_by)
    if problem:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=problem)
    return partials


async def _retotal_full_beside(partial: InvoiceDetails) -> None:
    """A partial invoice was voided, restored, deleted or re-totalled, so the
    full invoice on the same orders (if one is live) now has a different
    balance to bill. Only a draft full invoice is touched: an issued one is
    frozen. Keeps the GST heads it was raised under, like
    services/invoice_totals.py does."""
    candidates = await InvoiceDetails.find(
        InvoiceDetails.is_deleted == False,
        InvoiceDetails.type == InvoiceType.standard,
        In(InvoiceDetails.sales_ids, partial.sales_ids),
    ).to_list()
    full = next(
        (c for c in candidates if not is_partial(c) and set(c.sales_ids) == set(partial.sales_ids)),
        None,
    )
    if full is None or not is_draft(full):
        return
    sales_orders = await _get_sales_orders_or_404(full.sales_ids)
    totals = billed_totals(full, sales_orders, partials_alongside(full, candidates))
    if totals == (full.total_amount_before_tax, full.total_tax_amount, full.total_amount_after_tax):
        return
    full.total_amount_before_tax, full.total_tax_amount, full.total_amount_after_tax = totals
    if full.tax_kind is not None:
        split = split_tax(0.0, full.total_tax_amount, full.tax_kind)
        full.total_igst_amount = split.igst_amount
        full.total_cgst_amount = split.cgst_amount
        full.total_sgst_amount = split.sgst_amount
    await full.save()


async def resolve_invoice_customer_id(invoice: InvoiceDetails) -> int | None:
    """The client an invoice is billed to, whichever kind it is.

    Proforma invoices carry their own cust_id; standard ones derive it from
    the sales orders they were raised against (all of which share one
    customer — enforced in create_new_invoice). Used here to build a PDF and
    by routes/customer_invoices.py to decide whether a signed-in client is
    allowed to see a given invoice at all.
    """
    if invoice.type == InvoiceType.proforma:
        return invoice.cust_id

    sales_orders = await _get_sales_orders_or_404(invoice.sales_ids)
    return sales_orders[0].cust_id if sales_orders else None


def _apply_payment_state(invoice: InvoiceDetails, status_value: InvoiceStatus, paid_on: date | None) -> None:
    """Set the invoice's status and keep its payment date in step with it.

    Paid: the date given, else the one already on file, else today — so
    flipping an invoice to paid records the day without anyone typing it,
    and re-saving a paid invoice never moves a date already entered. Unpaid:
    no payment date at all.
    """
    if status_value == InvoiceStatus.paid:
        if paid_on is not None:
            # "Today" is Indian time (see customer_points.today), not the
            # server's clock, which may still be on yesterday.
            if paid_on > today():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail="the payment date can't be in the future"
                )
            invoice.paid_on = datetime.combine(paid_on, time.min)
        elif invoice.paid_on is None:
            invoice.paid_on = datetime.combine(today(), time.min)
    else:
        invoice.paid_on = None
    invoice.status = status_value


def _reject_edit_while_cancelled(invoice: InvoiceDetails, stays_cancelled: bool) -> None:
    # A cancelled invoice is a record of what was issued, so it only ever
    # changes by being restored first. Saving one also re-snapshots its totals
    # and would lose its voided_by_cancellation mark.
    if invoice.is_deleted and stays_cancelled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="this invoice is cancelled — restore it to make changes"
        )


def _earns_points(invoice: InvoiceDetails) -> bool:
    return invoice.status == InvoiceStatus.paid and not invoice.is_deleted


async def _sync_points_if_payment_changed(invoice: InvoiceDetails, earned_before: bool) -> None:
    # A paid invoice earns its client 5% of it in points (see
    # services/customer_points.py). Only synced when the save actually moved
    # the invoice into or out of "paid and live": re-saving an invoice that
    # was already paid must not reinstate a reward an admin has since
    # withdrawn from the client's form.
    if _earns_points(invoice) != earned_before:
        await sync_invoice_reward(invoice, lambda: resolve_invoice_customer_id(invoice))


async def _validate_customer_exists(cust_id: int) -> None:
    customer = await CustomerDetails.get(cust_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="customer not found")


async def _validate_products_exist(product_ids: list[int], reject_deleted: bool = False) -> None:
    # reject_deleted is on for creates only. A soft-deleted product must not
    # be pickable on something new (it isn't offered by the frontend's picker
    # either — see the isDeleted filter in the form modals), but an existing
    # document that already lists one still has to be editable, so updates
    # only check that the product exists at all.
    products = await ProductDetails.find(In(ProductDetails.id, product_ids)).to_list()
    products_by_id = {product.id: product for product in products}
    for product_id in product_ids:
        if product_id not in products_by_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"product {product_id} not found")
        if reject_deleted and products_by_id[product_id].is_deleted:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail=f"product {product_id} has been deleted"
            )


# What the delivery line prints as. 996511 is the SAC for road transport of
# goods: delivery billed alongside a sale is a service supply in its own
# right, so GSTR-1 wants a SAC on it rather than any of the goods' HSN codes.
# Change both here and nowhere else — the PDF and the client portal read
# them from this one place.
DELIVERY_LINE_LABEL = "Delivery charge"
DELIVERY_SAC_CODE = "996511"


@dataclass
class DeliveryChargeLine:
    """One sales order's delivery charge, as a billable invoice line."""

    amount: float
    tax_perc: float

    @property
    def tax_amount(self) -> float:
        # delivery_tax_amount, not a second formula: the order's stored
        # total_tax_amount was computed with it, and a line that disagreed
        # with it by even a paisa would print an invoice that doesn't add up
        # to its own total.
        return delivery_tax_amount(self.amount, self.tax_perc)

    @property
    def total(self) -> float:
        return self.amount + self.tax_amount


def delivery_charge_lines(sales_orders: list[SalesOrders]) -> list[DeliveryChargeLine]:
    """One line per linked sales order that carries a delivery charge.

    Not merged into a single line when an invoice covers several orders:
    those can have been delivered under different arrangements, and so at
    different rates — one merged figure would then reconcile with neither.
    Orders with no delivery charge contribute nothing, which is every order
    raised before the field existed.
    """
    return [
        DeliveryChargeLine(amount=order.delivery_charge, tax_perc=order.delivery_tax_perc)
        for order in sales_orders
        if order.delivery_charge
    ]


@dataclass
class _TaxContext:
    """The GST facts an invoice freezes at the moment it's raised."""

    kind: TaxKind
    place_of_supply_code: str
    place_of_supply_name: str

    def totals(self, total_tax_amount: float) -> tuple[float, float, float]:
        """`total_tax_amount` split into (igst, cgst, sgst)."""
        split = split_tax(0.0, total_tax_amount, self.kind)
        return split.igst_amount, split.cgst_amount, split.sgst_amount


async def _tax_context_for_customer(cust_id: int) -> _TaxContext:
    """Decides IGST vs CGST+SGST for a sale to `cust_id`.

    Compares the client's state against our own (the profile's state_code),
    both of which fall back to their party's GSTIN prefix for records
    predating the state field. A client with no GSTIN but a state on file is
    handled correctly here: a same-state supply to an unregistered buyer is
    still CGST+SGST.
    """
    customer = await CustomerDetails.get(cust_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="customer not found")

    personal = await get_personal_details()
    buyer_state = resolve_state_code(customer.state_code, customer.company_gst)
    seller_state = resolve_state_code(personal.get("state_code"), personal.get("gstin"))

    return _TaxContext(
        kind=tax_kind_for(buyer_state, seller_state),
        place_of_supply_code=buyer_state or "",
        place_of_supply_name=state_name_for_code(buyer_state) or "",
    )


def _apply_tax_context(invoice: InvoiceDetails, context: _TaxContext, total_tax: float) -> None:
    igst, cgst, sgst = context.totals(total_tax)
    invoice.tax_kind = context.kind
    invoice.place_of_supply_code = context.place_of_supply_code
    invoice.place_of_supply_name = context.place_of_supply_name
    invoice.total_igst_amount = igst
    invoice.total_cgst_amount = cgst
    invoice.total_sgst_amount = sgst


def _compute_line_items_and_totals(
    quantities: list[int], rates: list[float], tax_percs: list[float]
) -> tuple[list[float], list[float], float, float, float]:
    line_totals_before_tax = [quantity * rate for quantity, rate in zip(quantities, rates)]
    tax_amounts = [
        line_total * (tax_perc / 100) for line_total, tax_perc in zip(line_totals_before_tax, tax_percs)
    ]
    total_before_tax = sum(line_totals_before_tax)
    total_tax = sum(tax_amounts)
    total_after_tax = total_before_tax + total_tax
    return line_totals_before_tax, tax_amounts, total_before_tax, total_tax, total_after_tax


async def _insert_proforma_summary_rows(
    invoice_id: int,
    product_ids: list[int],
    quantities: list[int],
    rates: list[float],
    tax_percs: list[float],
    tax_amounts: list[float],
    line_totals_before_tax: list[float],
) -> None:
    for product_id, quantity, rate, tax_perc, tax_amount, line_total_before_tax in zip(
        product_ids, quantities, rates, tax_percs, tax_amounts, line_totals_before_tax
    ):
        summary_id = await get_next_id(
            ProformaInvoiceSummaryIdCounter, "next_proforma_invoice_summary_id", ProformaInvoiceSummary
        )
        await ProformaInvoiceSummary(
            id=summary_id,
            invoice_id=invoice_id,
            product_id=product_id,
            quantity=quantity,
            rate=rate,
            tax_perc=tax_perc,
            tax_amount=tax_amount,
            total=line_total_before_tax + tax_amount,
        ).insert()


@router.post("/create_new_invoice", response_model=CreateNewInvoiceResponse)
async def create_new_invoice(
    payload: CreateNewInvoiceRequest,
    _: User | None = Depends(require_section(Section.invoices)),
) -> CreateNewInvoiceResponse:
    sales_orders = await _get_sales_orders_or_404(payload.sales_ids)
    _check_same_customer(sales_orders)
    await _check_not_cancelled(sales_orders)
    # Unsaved stand-in (id 0, which no real invoice has) so the billing
    # rules can be run on what is about to be raised.
    draft = InvoiceDetails.model_construct(
        id=0,
        sales_ids=payload.sales_ids,
        type=InvoiceType.standard,
        is_deleted=False,
        billing=payload.billing,
        partial_percent=payload.partial_percent,
        partial_amount=payload.partial_amount,
    )
    partials = await _check_billing_room(sales_orders, draft)
    total_before_tax, total_tax, total_after_tax = billed_totals(draft, sales_orders, partials)
    # All linked sales orders share one customer (just enforced above).
    tax_context = await _tax_context_for_customer(sales_orders[0].cust_id)
    total_igst, total_cgst, total_sgst = tax_context.totals(total_tax)

    # Raised as a draft, without a number: the number is drawn from the
    # financial-year series when it is issued (see issue_invoice), so a
    # draft that is deleted instead never leaves a gap in it.
    invoice_id = await get_next_id(InvoiceIdCounter, "next_invoice_id", InvoiceDetails)

    invoice = InvoiceDetails(
        id=invoice_id,
        invoice_no=None,
        invoice_fy_start_year=None,
        state=InvoiceState.draft,
        date=payload.date,
        sales_ids=payload.sales_ids,
        quotation_id=None,
        total_amount_before_tax=total_before_tax,
        total_tax_amount=total_tax,
        total_amount_after_tax=total_after_tax,
        tax_kind=tax_context.kind,
        place_of_supply_code=tax_context.place_of_supply_code,
        place_of_supply_name=tax_context.place_of_supply_name,
        total_igst_amount=total_igst,
        total_cgst_amount=total_cgst,
        total_sgst_amount=total_sgst,
        type=InvoiceType.standard,
        billing=payload.billing,
        partial_percent=payload.partial_percent,
        partial_amount=payload.partial_amount,
        due_date=payload.due_date,
        online_or_offline=payload.online_or_offline,
        transport=payload.transport,
        notes=payload.notes,
    )
    await invoice.insert()

    return CreateNewInvoiceResponse(
        message="draft invoice created", id=invoice_id, invoice_no_display=format_sales_invoice_no(invoice)
    )


@router.post("/create_new_proforma_invoice", response_model=CreateNewProformaInvoiceResponse)
async def create_new_proforma_invoice(
    payload: CreateNewProformaInvoiceRequest,
    _: User | None = Depends(require_section(Section.invoices)),
) -> CreateNewProformaInvoiceResponse:
    await _validate_customer_exists(payload.cust_id)
    await _validate_products_exist(payload.product_ids, reject_deleted=True)

    line_totals_before_tax, tax_amounts, total_before_tax, total_tax, total_after_tax = (
        _compute_line_items_and_totals(payload.quantities, payload.rates, payload.tax_percs)
    )
    tax_context = await _tax_context_for_customer(payload.cust_id)
    total_igst, total_cgst, total_sgst = tax_context.totals(total_tax)

    invoice_no = await get_next_id(ProformaInvoiceNoCounterMaster, "next_invoice_no", InvoiceDetails)
    invoice_id = await get_next_id(InvoiceIdCounter, "next_invoice_id", InvoiceDetails)

    invoice = InvoiceDetails(
        id=invoice_id,
        invoice_no=invoice_no,
        date=payload.date,
        quotation_id=None,
        cust_id=payload.cust_id,
        total_amount_before_tax=total_before_tax,
        total_tax_amount=total_tax,
        total_amount_after_tax=total_after_tax,
        tax_kind=tax_context.kind,
        place_of_supply_code=tax_context.place_of_supply_code,
        place_of_supply_name=tax_context.place_of_supply_name,
        total_igst_amount=total_igst,
        total_cgst_amount=total_cgst,
        total_sgst_amount=total_sgst,
        type=InvoiceType.proforma,
        due_date=payload.due_date,
        online_or_offline=OnlineOrOffline.offline,
        transport="",
        description=payload.description,
        notes=payload.notes,
    )
    await invoice.insert()

    await _insert_proforma_summary_rows(
        invoice_id,
        payload.product_ids,
        payload.quantities,
        payload.rates,
        payload.tax_percs,
        tax_amounts,
        line_totals_before_tax,
    )

    # Same reasoning as create_new_quotation — the frontend's "Generate"
    # button needs the id immediately to chain straight into
    # GET /admin/get_invoice_pdf without a second round trip.
    return CreateNewProformaInvoiceResponse(
        message="proforma invoice successfully created",
        id=invoice_id,
        invoice_no_display=format_sales_invoice_no(invoice),
    )


def _to_invoice_detail_item(
    invoice: InvoiceDetails, proforma_summaries: list[ProformaInvoiceSummary], orders_changed: bool = False
) -> InvoiceDetailItem:
    return InvoiceDetailItem(
        id=invoice.id,
        invoice_no=invoice.invoice_no,
        invoice_no_display=format_sales_invoice_no(invoice),
        date=invoice.date,
        sales_ids=invoice.sales_ids,
        quotation_id=invoice.quotation_id,
        cust_id=invoice.cust_id,
        type=invoice.type,
        billing=invoice.billing,
        partial_percent=invoice.partial_percent,
        partial_amount=invoice.partial_amount,
        due_date=invoice.due_date,
        online_or_offline=invoice.online_or_offline,
        transport=invoice.transport,
        status=invoice.status,
        paid_on=invoice.paid_on.date() if invoice.paid_on else None,
        product_ids=[item.product_id for item in proforma_summaries],
        quantities=[item.quantity for item in proforma_summaries],
        rates=[item.rate for item in proforma_summaries],
        tax_percs=[item.tax_perc for item in proforma_summaries],
        description=invoice.description,
        notes=invoice.notes,
        total_amount_before_tax=invoice.total_amount_before_tax,
        total_tax_amount=invoice.total_tax_amount,
        total_amount_after_tax=invoice.total_amount_after_tax,
        is_deleted=invoice.is_deleted,
        state=invoice.state,
        issued_at=invoice.issued_at,
        issued_by=invoice.issued_by,
        orders_changed=orders_changed,
    )


@router.get("/get_invoice_details", response_model=list[InvoiceDetailItem])
async def get_invoice_details(
    _: User | None = Depends(require_section(Section.invoices)),
) -> list[InvoiceDetailItem]:
    # Cancelled ones included: the invoices page shows them as such, so a
    # number in the series never goes unexplained.
    invoices = await InvoiceDetails.find_all().to_list()
    if not invoices:
        return []

    proforma_ids = [invoice.id for invoice in invoices if invoice.type == InvoiceType.proforma]
    summaries = (
        await ProformaInvoiceSummary.find(In(ProformaInvoiceSummary.invoice_id, proforma_ids)).to_list()
        if proforma_ids
        else []
    )
    summaries_by_invoice_id: dict[int, list[ProformaInvoiceSummary]] = {}
    for summary in summaries:
        summaries_by_invoice_id.setdefault(summary.invoice_id, []).append(summary)

    # Which issued invoices no longer match their sales orders. One query for
    # every order any live issued invoice lists, then worked out in memory.
    live_standard = [
        invoice for invoice in invoices if invoice.type == InvoiceType.standard and not invoice.is_deleted
    ]
    issued_order_ids = sorted(
        {sales_id for invoice in live_standard if not is_draft(invoice) for sales_id in invoice.sales_ids}
    )
    orders_by_id = (
        {order.id: order for order in await SalesOrders.find(In(SalesOrders.id, issued_order_ids)).to_list()}
        if issued_order_ids
        else {}
    )

    return [
        _to_invoice_detail_item(
            invoice,
            summaries_by_invoice_id.get(invoice.id, []),
            issued_invoice_out_of_sync(invoice, orders_by_id, live_standard),
        )
        for invoice in invoices
    ]


@router.post("/update_invoice_details", response_model=UpdateInvoiceDetailsResponse)
async def update_invoice_details(
    payload: UpdateInvoiceDetailsRequest,
    _: User | None = Depends(require_section(Section.invoices)),
) -> UpdateInvoiceDetailsResponse:
    invoice = await InvoiceDetails.get(payload.id)
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="invoice not found")
    if invoice.type != InvoiceType.standard:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="use update_proforma_invoice_details for proforma invoices",
        )
    _reject_edit_while_cancelled(invoice, payload.is_deleted)

    if is_draft(invoice):
        await _update_draft_invoice(invoice, payload)
    else:
        await _update_issued_invoice(invoice, payload)
    return UpdateInvoiceDetailsResponse(message="invoice updated successfully")


async def _update_draft_invoice(invoice: InvoiceDetails, payload: UpdateInvoiceDetailsRequest) -> None:
    """Everything on a draft is open, billing included, and its totals and
    GST heads are re-worked from its sales orders as they stand now."""
    if payload.is_deleted:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="a draft isn't cancelled, it's deleted: use Delete draft",
        )
    if payload.status != InvoiceStatus.unpaid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="a draft can't be marked paid: issue it first",
        )

    billing_before = (invoice.billing, invoice.partial_percent, invoice.partial_amount)
    if payload.billing is not None:
        invoice.billing = payload.billing
        invoice.partial_percent = payload.partial_percent
        invoice.partial_amount = payload.partial_amount

    sales_orders = await _get_sales_orders_or_404(invoice.sales_ids)
    await _check_not_cancelled(sales_orders)
    partials = await _check_billing_room(sales_orders, invoice, exclude_invoice_id=invoice.id, draft_partial=True)
    total_before_tax, total_tax, total_after_tax = billed_totals(invoice, sales_orders, partials)

    totals_changed = (total_before_tax, total_tax) != (invoice.total_amount_before_tax, invoice.total_tax_amount)
    invoice.date = payload.date
    invoice.total_amount_before_tax = total_before_tax
    invoice.total_tax_amount = total_tax
    invoice.total_amount_after_tax = total_after_tax
    _apply_tax_context(invoice, await _tax_context_for_customer(sales_orders[0].cust_id), total_tax)
    invoice.due_date = payload.due_date
    invoice.online_or_offline = payload.online_or_offline
    invoice.transport = payload.transport
    invoice.notes = payload.notes
    await invoice.save()

    billing_changed = billing_before != (invoice.billing, invoice.partial_percent, invoice.partial_amount)
    # A partial changing size moves the balance a full invoice beside it
    # bills, and so does one turning into a full invoice or back.
    if billing_changed or (is_partial(invoice) and totals_changed):
        await _retotal_full_beside(invoice)


async def _update_issued_invoice(invoice: InvoiceDetails, payload: UpdateInvoiceDetailsRequest) -> None:
    """An issued invoice is frozen. Only its payment state moves, and it can
    be cancelled or restored. Every other field in the payload is ignored,
    so nothing on the document that went out can change."""
    if payload.billing is not None and (payload.billing, payload.partial_percent, payload.partial_amount) != (
        invoice.billing,
        invoice.partial_percent,
        invoice.partial_amount,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="this invoice has been issued, so its billing can't be changed",
        )

    voiding_changed = invoice.is_deleted != payload.is_deleted
    # Restoring a voided invoice re-claims its share of its sales orders, so
    # it has to pass the same billing checks a new invoice does: other
    # invoices may have been raised against them while this one was void.
    # Its figures stay the ones it was issued with.
    if invoice.is_deleted and not payload.is_deleted:
        sales_orders = await _get_sales_orders_or_404(invoice.sales_ids)
        await _check_not_cancelled(sales_orders)
        await _check_billing_room(sales_orders, invoice, exclude_invoice_id=invoice.id)

    earned_before = _earns_points(invoice)
    _apply_payment_state(invoice, payload.status, payload.paid_on)
    invoice.is_deleted = payload.is_deleted
    # An admin deciding this invoice's fate outranks the cancellation that
    # voided it, so un-cancelling its order later mustn't act on it again.
    invoice.voided_by_cancellation = False
    await invoice.save()
    await _sync_points_if_payment_changed(invoice, earned_before)
    if is_partial(invoice) and voiding_changed:
        await _retotal_full_beside(invoice)


async def _draft_partials_beside(invoice: InvoiceDetails) -> list[InvoiceDetails]:
    candidates = await InvoiceDetails.find(
        InvoiceDetails.is_deleted == False,
        InvoiceDetails.type == InvoiceType.standard,
        In(InvoiceDetails.sales_ids, invoice.sales_ids),
    ).to_list()
    return [other for other in partials_alongside(invoice, candidates) if is_draft(other)]


def _issuer_name(user: User | None) -> str:
    if user is None:
        return ""
    return user.name or user.mail


@router.post("/issue_invoice", response_model=IssueInvoiceResponse)
async def issue_invoice(
    payload: IssueInvoiceRequest,
    user: User | None = Depends(require_section(Section.invoices)),
) -> IssueInvoiceResponse:
    """Turns a draft into the invoice that goes out, and freezes it.

    Re-works its figures from its sales orders one last time, draws its
    number from the financial-year series of its date, and copies the line
    items and party details the PDF prints onto the row, so later edits to
    the orders, products or client can't change it. From here on only its
    payment state changes (see _update_issued_invoice).
    """
    invoice = await InvoiceDetails.get(payload.id)
    if invoice is None or invoice.type != InvoiceType.standard:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="invoice not found")
    if invoice.is_deleted:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="this invoice is cancelled")
    if not is_draft(invoice):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="this invoice has already been issued")

    sales_orders = await _get_sales_orders_or_404(invoice.sales_ids)
    await _check_not_cancelled(sales_orders)
    partials = await _check_billing_room(sales_orders, invoice, exclude_invoice_id=invoice.id, draft_partial=True)
    # The balance invoice prints a "Less: advance billed on <number>" row per
    # partial before it, so those need their numbers first.
    if not is_partial(invoice):
        drafts = await _draft_partials_beside(invoice)
        if drafts:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="issue or delete the draft partial invoice(s) on these orders first: "
                + ", ".join(format_sales_invoice_no(other) for other in drafts),
            )

    total_before_tax, total_tax, total_after_tax = billed_totals(invoice, sales_orders, partials)
    invoice.total_amount_before_tax = total_before_tax
    invoice.total_tax_amount = total_tax
    invoice.total_amount_after_tax = total_after_tax
    _apply_tax_context(invoice, await _tax_context_for_customer(sales_orders[0].cust_id), total_tax)
    lines, party = await live_standard_invoice_content(invoice, sales_orders)

    # Claimed atomically before the number is drawn, so a double click (or
    # two admins at once) can't issue it twice and burn a second number.
    claimed = await InvoiceDetails.get_pymongo_collection().update_one(
        {"_id": invoice.id, "state": InvoiceState.draft.value},
        {"$set": {"state": InvoiceState.issued.value}},
    )
    if claimed.modified_count != 1:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="this invoice has already been issued")

    # Standard invoices are numbered per financial year (H/26-27/12), so the
    # invoice's own date, not today's, picks which year's series it comes
    # out of, and back-dating an invoice into the previous year lands it at
    # the end of that year's series rather than jumping this one's.
    fy_start_year = financial_year_start_year(invoice.date)
    invoice.invoice_no = await get_next_scoped_id(StandardInvoiceNoCounterMaster, "next_invoice_no", fy_start_year)
    invoice.invoice_fy_start_year = fy_start_year
    invoice.state = InvoiceState.issued
    invoice.issued_at = datetime.now(timezone.utc)
    invoice.issued_by = _issuer_name(user)
    invoice.issued_lines = [IssuedInvoiceLine(**asdict(line)) for line in lines]
    invoice.issued_party = party
    invoice.status = InvoiceStatus.unpaid
    invoice.paid_on = None
    await invoice.save()

    return IssueInvoiceResponse(message="invoice issued", invoice_no_display=format_sales_invoice_no(invoice))


@router.post("/resync_issued_invoice", response_model=ResyncIssuedInvoiceResponse)
async def resync_issued_invoice(
    payload: ResyncIssuedInvoiceRequest,
    user: User | None = Depends(require_administrator),
) -> ResyncIssuedInvoiceResponse:
    """Brings an ISSUED invoice back in line with its sales orders after one
    of them was edited, keeping its number, date and issue record.

    The deliberate exception to "an issued invoice is frozen", and so
    Administrator-only, and only while it is unpaid and not cancelled: a
    paid one is money already received against the figures that went out,
    so it has to go back to unpaid first. Works out its totals, GST heads,
    line items and party block exactly as issue_invoice does and freezes
    those in place of the old ones. The client gets the updated PDF only if
    someone sends it to them again.
    """
    invoice = await InvoiceDetails.get(payload.id)
    if invoice is None or invoice.type != InvoiceType.standard:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="invoice not found")
    if invoice.is_deleted:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="this invoice is cancelled")
    if is_draft(invoice):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="a draft already follows its sales orders: there is nothing to update",
        )
    if invoice.status != InvoiceStatus.unpaid:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="this invoice is paid: mark it unpaid first if its figures really need to change",
        )

    sales_orders = await _get_sales_orders_or_404(invoice.sales_ids)
    await _check_not_cancelled(sales_orders)
    partials = await _check_billing_room(sales_orders, invoice, exclude_invoice_id=invoice.id, draft_partial=True)

    totals_before = (invoice.total_amount_before_tax, invoice.total_tax_amount, invoice.total_amount_after_tax)
    total_before_tax, total_tax, total_after_tax = billed_totals(invoice, sales_orders, partials)
    invoice.total_amount_before_tax = total_before_tax
    invoice.total_tax_amount = total_tax
    invoice.total_amount_after_tax = total_after_tax
    _apply_tax_context(invoice, await _tax_context_for_customer(sales_orders[0].cust_id), total_tax)
    lines, party = await live_standard_invoice_content(invoice, sales_orders)
    invoice.issued_lines = [IssuedInvoiceLine(**asdict(line)) for line in lines]
    invoice.issued_party = party
    await invoice.save()

    totals_changed = totals_before != (total_before_tax, total_tax, total_after_tax)
    invoice_no_display = format_sales_invoice_no(invoice)
    # No audit field on the row for this yet, so the server log is the record.
    logger.info(
        "issued invoice %s (id %s) re-synced from its sales orders by %s: %s -> %s",
        invoice_no_display,
        invoice.id,
        _issuer_name(user) or "(auth disabled)",
        totals_before,
        (total_before_tax, total_tax, total_after_tax),
    )
    # A partial changing size moves the balance the full invoice beside it
    # bills: a draft one follows at once, an issued one then shows as out of
    # sync and can be re-synced the same way.
    if is_partial(invoice) and totals_changed:
        await _retotal_full_beside(invoice)

    return ResyncIssuedInvoiceResponse(
        message="invoice updated from its sales orders",
        invoice_no_display=invoice_no_display,
        totals_changed=totals_changed,
    )


@router.post("/delete_draft_invoice", response_model=DeleteDraftInvoiceResponse)
async def delete_draft_invoice(
    payload: DeleteDraftInvoiceRequest,
    _: User | None = Depends(require_section(Section.invoices)),
) -> DeleteDraftInvoiceResponse:
    """Deletes a draft outright. It never had a number, so there is nothing
    in the series to account for. An issued invoice is cancelled instead."""
    invoice = await InvoiceDetails.get(payload.id)
    if invoice is None or invoice.type != InvoiceType.standard:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="invoice not found")
    if not is_draft(invoice):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="only a draft can be deleted; an issued invoice is cancelled instead",
        )
    await invoice.delete()
    if is_partial(invoice):
        await _retotal_full_beside(invoice)
    return DeleteDraftInvoiceResponse(message="draft deleted")


@router.post("/update_invoice_status", response_model=UpdateInvoiceStatusResponse)
async def update_invoice_status(
    payload: UpdateInvoiceStatusRequest,
    _: User | None = Depends(require_section(Section.invoices)),
) -> UpdateInvoiceStatusResponse:
    """Mark one invoice paid or unpaid, and nothing else.

    Backs the status dropdown in each row of the admin sales invoices table.
    update_invoice_details can set the status too, but only as part of
    re-saving the whole invoice: it re-snapshots the totals off the linked
    sales orders and re-decides the tax context (IGST vs CGST+SGST) against
    the client's current state. Both are the right thing to do when an admin
    has reviewed the invoice on the form; neither is something recording a
    payment should quietly do to a document already sent out.

    Unlike its sales order counterpart, stock doesn't move here. What
    payment state does feed is the accounts module, which reads
    outstanding/overdue straight off this field (see routes/accounts.py),
    and the client's loyalty points: marking an invoice paid earns them 5%
    of it, and putting it back to unpaid withdraws whatever of that is
    still unspent (see services/customer_points.py).
    """
    invoice = await InvoiceDetails.get(payload.id)
    if invoice is None or invoice.is_deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="invoice not found")

    # A proforma invoice is not a payable document - it carries a due date
    # rather than a payment state, which is also why the admin table only
    # shows the Status column on the standard side.
    if invoice.type != InvoiceType.standard:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="a proforma invoice has no payment status",
        )

    earned_before = _earns_points(invoice)
    _apply_payment_state(invoice, payload.status, payload.paid_on)
    await invoice.save()
    await _sync_points_if_payment_changed(invoice, earned_before)

    return UpdateInvoiceStatusResponse(
        message="invoice status updated successfully",
        paid_on=invoice.paid_on.date() if invoice.paid_on else None,
    )


@router.post("/update_proforma_invoice_details", response_model=UpdateProformaInvoiceDetailsResponse)
async def update_proforma_invoice_details(
    payload: UpdateProformaInvoiceDetailsRequest,
    _: User | None = Depends(require_section(Section.invoices)),
) -> UpdateProformaInvoiceDetailsResponse:
    invoice = await InvoiceDetails.get(payload.id)
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="invoice not found")
    if invoice.type != InvoiceType.proforma:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="use update_invoice_details for standard invoices",
        )
    _reject_edit_while_cancelled(invoice, payload.is_deleted)

    await _validate_customer_exists(payload.cust_id)
    await _validate_products_exist(payload.product_ids)

    line_totals_before_tax, tax_amounts, total_before_tax, total_tax, total_after_tax = (
        _compute_line_items_and_totals(payload.quantities, payload.rates, payload.tax_percs)
    )

    invoice.cust_id = payload.cust_id
    invoice.date = payload.date
    invoice.due_date = payload.due_date
    invoice.total_amount_before_tax = total_before_tax
    invoice.total_tax_amount = total_tax
    invoice.total_amount_after_tax = total_after_tax
    _apply_tax_context(invoice, await _tax_context_for_customer(payload.cust_id), total_tax)
    invoice.description = payload.description
    invoice.notes = payload.notes
    invoice.is_deleted = payload.is_deleted
    await invoice.save()

    await ProformaInvoiceSummary.find(ProformaInvoiceSummary.invoice_id == invoice.id).delete()
    await _insert_proforma_summary_rows(
        invoice.id,
        payload.product_ids,
        payload.quantities,
        payload.rates,
        payload.tax_percs,
        tax_amounts,
        line_totals_before_tax,
    )

    return UpdateProformaInvoiceDetailsResponse(message="proforma invoice updated successfully")


def line_discount_and_taxable_value(summary: SalesSummary) -> dict[str, float]:
    # #sales_summary stores the GROSS rate but a NET total: the costing
    # sheet's per-product discount and the order's overall discount are both
    # taken off the line subtotal before tax is charged, and only the result
    # is kept (see _compute_line_items_and_totals in routes/sales_orders.py).
    # So the discount has to be read back out of the gap between the two, or
    # the invoice prints a quantity x rate that doesn't reconcile with its own
    # Total row — which is exactly what it used to do.
    taxable_value = round(summary.total - summary.tax_amount, 2)
    # max() guards the float noise on an undiscounted line, which would
    # otherwise print "-0.00".
    return {
        "discount": max(round(summary.quantity * summary.rate - taxable_value, 2), 0.0),
        "taxable_value": taxable_value,
    }


async def _build_standard_invoice_pdf_inputs(summaries: list[SalesSummary], cust_id: int):
    customer = await CustomerDetails.get(cust_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="customer not found")

    pocs = await CustomerPocDetails.find(CustomerPocDetails.customer_id == customer.id).to_list()
    customer_phone = pocs[0].contact_phone if pocs else ""

    product_ids = [summary.product_id for summary in summaries]
    products = await ProductDetails.find(In(ProductDetails.id, product_ids)).to_list()
    products_by_id = {product.id: product for product in products}

    line_items = [
        InvoiceLineItem(
            product_name=products_by_id[summary.product_id].product_name
            if summary.product_id in products_by_id
            else f"Product {summary.product_id}",
            hsn_code=products_by_id[summary.product_id].hsn_code if summary.product_id in products_by_id else "",
            quantity=summary.quantity,
            rate=summary.rate,
            **line_discount_and_taxable_value(summary),
            tax_perc=summary.tax_perc,
            tax_amount=summary.tax_amount,
            total=summary.total,
        )
        for summary in summaries
    ]

    return line_items, customer.registered_name, customer.address, customer_phone, customer.company_gst


async def _build_proforma_invoice_pdf_inputs(summaries: list[ProformaInvoiceSummary], cust_id: int | None):
    customer = await CustomerDetails.get(cust_id) if cust_id is not None else None
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="customer not found")

    pocs = await CustomerPocDetails.find(CustomerPocDetails.customer_id == customer.id).to_list()
    customer_phone = pocs[0].contact_phone if pocs else ""

    product_ids = [summary.product_id for summary in summaries]
    products = await ProductDetails.find(In(ProductDetails.id, product_ids)).to_list()
    products_by_id = {product.id: product for product in products}

    # First image per product, same "one representative thumbnail" convention
    # as get_quotation_pdf.
    images = await ProductImageDetails.find(In(ProductImageDetails.product_id, product_ids)).to_list()
    first_image_by_product_id: dict[int, str] = {}
    for image in images:
        first_image_by_product_id.setdefault(image.product_id, image.image_path)

    line_items = [
        ProformaInvoiceLineItem(
            product_name=products_by_id[summary.product_id].product_name
            if summary.product_id in products_by_id
            else f"Product {summary.product_id}",
            image_path=first_image_by_product_id.get(summary.product_id),
            unit_price=products_by_id[summary.product_id].actual_price
            if summary.product_id in products_by_id
            else summary.rate,
            rate=summary.rate,
            quantity=summary.quantity,
            tax_perc=summary.tax_perc,
            total=summary.total,
        )
        for summary in summaries
    ]

    return line_items, customer.registered_name, customer.address, customer_phone, customer.company_gst


async def live_standard_invoice_content(
    invoice: InvoiceDetails, sales_orders: list[SalesOrders]
) -> tuple[list[InvoiceLineItem], IssuedInvoiceParty]:
    """The grid and billed-to block a standard invoice prints, worked out
    from its sales orders, products and client as they are right now.

    What a draft always prints, and what issue_invoice (and the backfill in
    scripts/migrate_invoice_draft_state.py) freezes onto an invoice as it is
    issued. Reads the invoice's own stored totals for the "Less: ..." row,
    so those have to be final before this is called.
    """
    # All linked sales orders share one customer (enforced in
    # create_new_invoice), so any of them gives the right cust_id.
    cust_id = sales_orders[0].cust_id
    summaries = await SalesSummary.find(In(SalesSummary.sales_order_id, invoice.sales_ids)).to_list()
    line_items, customer_name, customer_address, customer_phone, customer_gstin = (
        await _build_standard_invoice_pdf_inputs(summaries, cust_id)
    )
    # Printed after the goods, the way a freight line sits at the foot of a
    # tax invoice. Its tax is already inside the invoice's stored totals
    # (they were snapshotted from these same orders), so this adds a row to
    # the grid without moving any of the figures under it.
    line_items += [
        InvoiceLineItem(
            product_name=DELIVERY_LINE_LABEL,
            hsn_code=DELIVERY_SAC_CODE,
            quantity=1,
            rate=line.amount,
            discount=0.0,
            taxable_value=line.amount,
            tax_perc=line.tax_perc,
            tax_amount=line.tax_amount,
            total=line.total,
            is_charge=True,
        )
        for line in delivery_charge_lines(sales_orders)
    ]
    line_items += await _billing_adjustment_lines(invoice, sales_orders)
    party = IssuedInvoiceParty(
        name=customer_name or "",
        address=customer_address or "",
        phone=customer_phone or "",
        gstin=customer_gstin or "",
    )
    return line_items, party


async def _generate_standard_invoice_pdf(invoice: InvoiceDetails, personal: dict[str, str]) -> tuple[bytes, str]:
    invoice_no_display = format_sales_invoice_no(invoice)
    draft = is_draft(invoice)
    if not draft and invoice.issued_lines is not None and invoice.issued_party is not None:
        # Issued: reprinted exactly as it went out, whatever has happened to
        # its orders, products or client since.
        line_items = [InvoiceLineItem(**line.model_dump()) for line in invoice.issued_lines]
        party = invoice.issued_party
    else:
        # A draft, or an issued invoice the backfill couldn't snapshot.
        line_items, party = await live_standard_invoice_content(
            invoice, await _get_sales_orders_or_404(invoice.sales_ids)
        )

    pdf_bytes = await generate_invoice_pdf(
        invoice_no=invoice_no_display,
        invoice_date=invoice.date,
        due_date=invoice.due_date,
        transport=invoice.transport,
        notes=invoice.notes,
        line_items=line_items,
        total_amount_before_tax=invoice.total_amount_before_tax,
        total_tax_amount=invoice.total_tax_amount,
        total_amount_after_tax=invoice.total_amount_after_tax,
        customer_name=party.name,
        customer_address=party.address,
        customer_phone=party.phone,
        customer_gstin=party.gstin,
        personal=personal,
        title_text="TAX INVOICE",
        is_online=invoice.online_or_offline == OnlineOrOffline.online,
        # The heads this invoice was raised under, not whatever the two
        # GSTINs say today (None for pre-tax_kind invoices, which the
        # renderer still derives from the GSTINs).
        tax_kind=invoice.tax_kind,
        place_of_supply_code=invoice.place_of_supply_code,
        cancelled=invoice.is_deleted,
        draft=draft,
    )
    filename = f"invoice-{invoice_no_filename_slug(invoice_no_display)}.pdf"
    return pdf_bytes, filename


def _adjustment_line(label: str, before_tax: float, tax: float) -> InvoiceLineItem:
    return InvoiceLineItem(
        product_name=label,
        hsn_code="",
        quantity=0,
        rate=0.0,
        discount=0.0,
        taxable_value=-before_tax,
        tax_perc=0.0,
        tax_amount=-tax,
        total=-round(before_tax + tax, 2),
        is_adjustment=True,
    )


async def _billing_adjustment_lines(invoice: InvoiceDetails, sales_orders: list[SalesOrders]) -> list[InvoiceLineItem]:
    """The "Less: ..." rows under the goods on a partial invoice, or on the
    full invoice that bills what partials left. The goods rows above them
    are always the orders' in full, so these take the grid down to what this
    invoice actually bills, and the printed totals still add up."""
    before_tax, tax, after_tax = order_totals(sales_orders)
    if is_partial(invoice):
        share = invoice.total_amount_after_tax / after_tax * 100 if after_tax else 0.0
        return [
            _adjustment_line(
                f"Advance invoice for {share:.2f}% of the order value. Less: the balance, not billed here",
                round(before_tax - invoice.total_amount_before_tax, 2),
                round(tax - invoice.total_tax_amount, 2),
            )
        ]
    others = await _live_standard_invoices_on(sales_orders, exclude_invoice_id=invoice.id)
    partials = sorted(partials_alongside(invoice, others), key=lambda other: other.date)
    return [
        _adjustment_line(
            f"Less: advance billed on {format_sales_invoice_no(other)} ({other.date.strftime('%d-%b-%Y')})",
            other.total_amount_before_tax,
            other.total_tax_amount,
        )
        for other in partials
    ]


async def build_invoice_pdf(invoice: InvoiceDetails) -> tuple[bytes, str]:
    """Renders `invoice` to (pdf_bytes, filename), standard or proforma.

    Shared by the admin download below and the client portal's own download
    (routes/customer_invoices.py) so a client is handed byte-for-byte the
    document the admin sees, never a lookalike rebuilt from a second code
    path.
    """
    invoice_no_display = format_sales_invoice_no(invoice)
    personal = await get_personal_details()

    if invoice.type == InvoiceType.standard:
        pdf_bytes, filename = await _generate_standard_invoice_pdf(invoice, personal)
    else:
        summaries = await ProformaInvoiceSummary.find(ProformaInvoiceSummary.invoice_id == invoice.id).to_list()
        line_items, customer_name, customer_address, customer_phone, customer_gstin = (
            await _build_proforma_invoice_pdf_inputs(summaries, invoice.cust_id)
        )

        pdf_bytes = await generate_proforma_invoice_pdf(
            invoice_no_display=invoice_no_display,
            invoice_date=invoice.date,
            due_date=invoice.due_date,
            line_items=line_items,
            total_amount_after_tax=invoice.total_amount_after_tax,
            description=invoice.description,
            notes=invoice.notes,
            customer_name=customer_name,
            customer_address=customer_address,
            customer_phone=customer_phone,
            customer_gstin=customer_gstin,
            personal=personal,
            cancelled=invoice.is_deleted,
        )
        filename = f"proforma-invoice-{invoice_no_filename_slug(invoice_no_display)}.pdf"

    return pdf_bytes, filename


def pdf_response(pdf_bytes: bytes, filename: str) -> Response:
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/get_invoice_pdf")
async def get_invoice_pdf(
    invoice_id: int,
    _: User | None = Depends(require_section(Section.invoices)),
) -> Response:
    invoice = await InvoiceDetails.get(invoice_id)
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="invoice not found")

    pdf_bytes, filename = await build_invoice_pdf(invoice)
    return pdf_response(pdf_bytes, filename)


@router.get("/get_invoices_pdf_zip")
async def get_invoices_pdf_zip(
    start_date: date,
    end_date: date,
    _: User | None = Depends(require_section(Section.invoices)),
) -> Response:
    # Standard invoices only, bounded by invoice date (not due date) —
    # bulk download is a "give me everything I raised this month" tool,
    # not something proforma invoices need yet.
    start_dt = datetime.combine(start_date, time.min)
    end_dt = datetime.combine(end_date, time.max)

    # Drafts left out: this is the set of documents that went out.
    invoices = await InvoiceDetails.find(
        InvoiceDetails.type == InvoiceType.standard,
        InvoiceDetails.is_deleted == False,
        InvoiceDetails.date >= start_dt,
        InvoiceDetails.date <= end_dt,
        NOT_DRAFT,
    ).to_list()

    if not invoices:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no invoices found in that date range")

    personal = await get_personal_details()

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for invoice in invoices:
            pdf_bytes, filename = await _generate_standard_invoice_pdf(invoice, personal)
            archive.writestr(filename, pdf_bytes)

    zip_filename = f"invoices-{start_date.isoformat()}-to-{end_date.isoformat()}.zip"
    return Response(
        content=buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{zip_filename}"'},
    )
