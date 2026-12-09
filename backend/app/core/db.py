# Manages the MongoDB client lifecycle and exposes the active database instance.
from datetime import datetime, timezone

from beanie import init_beanie
from beanie.operators import In, NotIn
from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import settings
from app.services.gst import TaxKind
from app.models import (
    Campaign,
    CampaignIdCounter,
    CampaignLead,
    CampaignLeadIdCounter,
    CatalogueDetails,
    CatalogueIdCounter,
    CatalogueImageDetails,
    CatalogueImageIdCounter,
    PriceListDetails,
    PriceListIdCounter,
    Category,
    CategoryIdCounter,
    CustomerDetails,
    CustomerIdCounter,
    CustomerPocDetails,
    CustomerPocIdCounter,
    CustomerPointsLot,
    CustomerPointsLotIdCounter,
    DatabaseContact,
    DatabaseContactIdCounter,
    EmailAttachment,
    EmailAttachmentIdCounter,
    EmailSend,
    EmailSendIdCounter,
    EmailSettings,
    EmailTemplate,
    EmailTemplateIdCounter,
    ExpenseDetails,
    ExpenseIdCounter,
    InquiryFormNode,
    InquiryFormNodeIdCounter,
    InquiryFormSubmission,
    InquiryFormSubmissionIdCounter,
    Inventory,
    InventoryHistory,
    InventoryHistoryIdCounter,
    InventoryIdCounter,
    HolidayEvent,
    HolidayEventIdCounter,
    InvoiceDetails,
    InvoiceIdCounter,
    InvoiceNoCounterMaster,
    Notification,
    NotificationIdCounter,
    NotificationRead,
    OrderNoCounterMaster,
    OrderStatusMaster,
    LetterDetails,
    LetterIdCounter,
    PersonalDetails,
    PrintingPurchaseInvoiceDetails,
    PrintingPurchaseInvoiceIdCounter,
    PrintingPurchaseInvoiceNoCounterMaster,
    PrintingPurchaseOrderIdCounter,
    PrintingPurchaseOrders,
    PrintingPurchaseSummary,
    PrintingPurchaseSummaryIdCounter,
    ProductDetails,
    ProductIdCounter,
    ProductImageDetails,
    ProductImageIdCounter,
    ProductInquiry,
    ProductInquiryIdCounter,
    ProformaInvoiceNoCounterMaster,
    ProformaInvoiceSummary,
    ProformaInvoiceSummaryIdCounter,
    PurchaseInvoiceDetails,
    PurchaseInvoiceIdCounter,
    PurchaseInvoiceNoCounterMaster,
    PurchaseOrderIdCounter,
    PurchaseOrders,
    PurchaseSummary,
    PurchaseSummaryIdCounter,
    QuotationDetails,
    QuotationIdCounter,
    QuotationNoCounterMaster,
    QuotationSummary,
    QuotationSummaryIdCounter,
    Role,
    RoleIdCounter,
    SYSTEM_ROLE_ID,
    SalesOrderCosting,
    SalesOrderCostingIdCounter,
    SalesOrderIdCounter,
    SalesOrders,
    SalesSummary,
    SalesSummaryIdCounter,
    StandardInvoiceNoCounterMaster,
    Inquiry,
    InquiryIdCounter,
    WorkStory,
    WorkStoryIdCounter,
    WorkGroup,
    WorkGroupIdCounter,
    TrackingLink,
    LeaveRequest,
    LeaveRequestIdCounter,
    CompanyHoliday,
    CompanyHolidayIdCounter,
    Employee,
    EmployeeIdCounter,
    SalaryDisbursement,
    SalaryDisbursementIdCounter,
    PushSettings,
    PushSubscription,
    Ticket,
    TicketIdCounter,
    TicketMessage,
    TicketMessageIdCounter,
    UnbilledPurchaseOrderIdCounter,
    UnbilledPurchaseOrders,
    UnbilledPurchaseSummary,
    UnbilledPurchaseSummaryIdCounter,
    User,
    UserIdCounter,
    VendorDetails,
    VendorIdCounter,
    VendorPocDetails,
    VendorPocIdCounter,
)

client: AsyncMongoClient | None = None

# Fixed seed rows for the sales order lifecycle — new sales orders default to
# "New" (looked up by name in routes/sales_orders.py) and the edit form's
# status dropdown, plus the sales orders tab's status filter tabs, are
# populated from this master list via get_order_status_list.
_ORDER_STATUS_SEED = [
    (1, "New"),
    (2, "Processing"),
    (3, "Delivered"),
    (4, "Completed"),
    # Terminal like "Completed", but the order fell through: it holds no
    # stock (not in _STOCK_DEDUCTED_STATUS_NAMES) and can't be invoiced
    # (see _check_not_cancelled in routes/invoices.py).
    (5, "Cancelled"),
]

# Initial values for the #personal_details EAV table (see
# app/services/personal_details.py for the attribute<->id mapping), taken
# from Handpikd's own details as supplied by the admin, cross-checked against
# a real invoice sample (invoice #20, Christ University, 04-Aug-2026).
# state_code/state_name are deliberately absent: their rows are seeded blank
# and derived from whatever `gstin` actually holds, by _with_state_filled_in
# in services/personal_details.py. Seeding a literal "08"/"Rajasthan" here
# would stick to a database whose admin has since changed the GSTIN, and
# every sale would then be billed under the wrong head.
_PERSONAL_DETAILS_SEED = {
    "gstin": "08DINPA7100K1ZA",
    "address": "PLOT NO. 20, GYAN VIHAR, SOGARIYA NEAR RAILWAY COLONY KOTA SUB POST OFFICE KOTA, Rajasthan - 324002",
    "name": "Alvis Abreo",
    "company_name": "Handpikd",
    "phone": "7411690399",
    "email": "info@handpikd.co",
    "website": "https://handpikd.co/",
    "bank_name": "HDFC Bank",
    "bank_branch": "HDFC GUMANPURA",
    "bank_account_name": "ALVIN DARYL ABREO",
    "bank_account_no": "50200113723422",
    "bank_ifsc": "HDFC0000167",
    "invoice_tnc": "\n".join(
        [
            "Goods once sold will not be taken back or exchanged.",
            "Any damage, shortage, or discrepancy must be reported within 48 hours of delivery.",
            "Risk passes to the buyer upon delivery; ownership remains with the seller until full payment is received.",
            "Orders once confirmed cannot be cancelled without seller approval and may attract cancellation charges.",
            "Products are supplied as per manufacturer specifications; no warranty unless explicitly stated.",
            "Seller's liability is limited to the invoice value of the goods supplied. All disputes are subject to Bangalore jurisdiction only.",
        ]
    ),
}

# `_seed_personal_details` only inserts rows that don't exist yet, so it never
# clobbers a value the admin has since edited by hand — but that also means
# it can't fix a value that was already seeded wrong. `gstin` was originally
# seeded with the *customer's* GSTIN from that same sample invoice instead of
# Handpikd's own (Handpikd's is Rajasthan-coded "08...", not Karnataka-coded
# "29..."), and `website` was missing the scheme/slash the sample uses.
# Corrected here, but only while the row still holds exactly that known-wrong
# value, so an admin's manual edit is never overwritten.
_PERSONAL_DETAILS_CORRECTIONS = {
    "gstin": ("29AAATC9128M1Z9", "08DINPA7100K1ZA"),
    "website": ("www.handpikd.co", "https://handpikd.co/"),
}


# The Information section's holiday / gifting calendar, as first supplied.
# (month, name, when, note). Seeded once by _seed_holiday_events; after that
# the team edits it on /admin/information and this list is never re-applied.
_HOLIDAY_EVENT_SEED: list[tuple[int, str, str, str]] = [
    (1, "New Year", "1st", ""),
    (1, "Lohri", "13th", ""),
    (1, "Makar Sankranti / Pongal", "14th-15th", ""),
    (1, "Republic Day", "26th", ""),
    (1, "Chinese New Year", "late Jan/early Feb", ""),
    (2, "Valentine's Day", "14th", ""),
    (2, "Employee Appreciation", "", "concepts tie-in"),
    (2, "Vasant Panchami", "", ""),
    (3, "International Women's Day", "8th", ""),
    (4, "Easter", "varies", ""),
    (4, "Earth Day", "22nd", ""),
    (4, "Corporate welcome kits", "", ""),
    (5, "Labour Day", "1st", ""),
    (6, "World Environment Day", "5th", ""),
    (6, "Father's Day", "3rd Sunday", ""),
    (8, "Indian Independence Day", "15th", ""),
    (8, "Raksha Bandhan", "", ""),
    (8, "Onam", "", ""),
    (9, "Teacher's Day", "5th", ""),
    (9, "Ganesh Chaturthi", "", ""),
    (10, "Durga Puja", "", ""),
    (10, "Dussehra", "", ""),
    (10, "Boss's Day", "16th", ""),
    (10, "Halloween", "31st", ""),
    (11, "Diwali", "", "the biggest corporate gifting season"),
    (11, "Black Friday", "", ""),
    (12, "Christmas", "25th", ""),
    (12, "New Year's Eve", "31st", ""),
    (12, "Year-end employee rewards & client appreciation", "", "season"),
]


def get_db() -> AsyncDatabase:
    if client is None:
        raise RuntimeError("MongoDB client is not connected")
    return client[settings.mongodb_db_name]


async def _seed_order_statuses() -> None:
    # Reconciles OrderStatusMaster with _ORDER_STATUS_SEED rather than only
    # seeding an empty collection, so renaming/removing a status here takes
    # effect on existing databases too. Any sales order pointing at a status
    # id that's being dropped falls back to the first seed row ("New").
    seed_ids = [status_id for status_id, _ in _ORDER_STATUS_SEED]

    stale_statuses = await OrderStatusMaster.find(NotIn(OrderStatusMaster.id, seed_ids)).to_list()
    if stale_statuses:
        stale_ids = [order_status.id for order_status in stale_statuses]
        orphaned_orders = await SalesOrders.find(In(SalesOrders.order_status_id, stale_ids)).to_list()
        for order in orphaned_orders:
            order.order_status_id = seed_ids[0]
            await order.save()
        for order_status in stale_statuses:
            await order_status.delete()

    for status_id, status_name in _ORDER_STATUS_SEED:
        existing = await OrderStatusMaster.get(status_id)
        if existing is None:
            await OrderStatusMaster(id=status_id, status_name=status_name).insert()
        elif existing.status_name != status_name:
            existing.status_name = status_name
            await existing.save()


async def _seed_system_role() -> None:
    # The built-in Administrator role (see SYSTEM_ROLE_ID in
    # app/models/role.py). Inserted if missing and forced back to
    # is_system=True, so a hand-edited document can't lock everyone out of
    # Users & Roles. Its name is left alone once it exists.
    existing = await Role.get(SYSTEM_ROLE_ID)
    if existing is None:
        await Role(id=SYSTEM_ROLE_ID, name="Administrator", sections=[], is_system=True).insert()
    elif not existing.is_system:
        existing.is_system = True
        await existing.save()


async def _seed_holiday_events() -> None:
    # Only ever runs on a database that has never had the calendar: the
    # counter document is the "already seeded" marker, so an admin who
    # deletes every entry doesn't see the defaults come back on restart.
    counters = HolidayEventIdCounter.get_pymongo_collection()
    if await counters.find_one({"_id": 1}) is not None:
        return
    if await HolidayEvent.find_all().count() > 0:
        return

    order_in_month: dict[int, int] = {}
    for event_id, (month, name, when, note) in enumerate(_HOLIDAY_EVENT_SEED, start=1):
        sort_order = order_in_month.get(month, 0)
        order_in_month[month] = sort_order + 1
        await HolidayEvent(id=event_id, month=month, name=name, when=when, note=note, sort_order=sort_order).insert()
    # Holds the last id used, same as get_next_id leaves it.
    await counters.insert_one({"_id": 1, "next_holiday_event_id": len(_HOLIDAY_EVENT_SEED)})


async def _backfill_admin_role_ids() -> None:
    db = get_db()
    # Users used to hold a single role_id before they could have several.
    # Carry it over into role_ids; the old field is left in place (unread)
    # so rolling back doesn't find admins with no role and promote them all
    # to Administrator below.
    async for doc in db["user"].find(
        {"role_ids": {"$exists": False}, "role_id": {"$ne": None}}, {"role_id": 1}
    ):
        await db["user"].update_one({"_id": doc["_id"]}, {"$set": {"role_ids": [doc["role_id"]]}})

    # Team accounts created before roles existed have no role at all, and
    # require_section treats "no role" as "no sections". Every one of them
    # had full access until then, so they keep it on the system role.
    await db["user"].update_many(
        {"role": "admin", "$or": [{"role_ids": {"$exists": False}}, {"role_ids": None}, {"role_ids": []}]},
        {"$set": {"role_ids": [SYSTEM_ROLE_ID]}},
    )


async def _seed_personal_details() -> None:
    # One row per app/services/personal_details.ATTRIBUTE_IDS entry,
    # inserted only if missing — never overwrites a value the admin has
    # already edited via the settings screen, same idempotent style as
    # _seed_order_statuses.
    from app.services.personal_details import ATTRIBUTE_IDS

    for attribute, row_id in ATTRIBUTE_IDS.items():
        existing = await PersonalDetails.get(row_id)
        if existing is None:
            await PersonalDetails(
                id=row_id, attribute=attribute, value=_PERSONAL_DETAILS_SEED.get(attribute, "")
            ).insert()
        elif existing.value == "" and _PERSONAL_DETAILS_SEED.get(attribute):
            # Bank details/T&C were seeded blank before real values existed
            # (see _PERSONAL_DETAILS_SEED's history) — fill them in now that
            # they're known, but only while still untouched/blank.
            existing.value = _PERSONAL_DETAILS_SEED[attribute]
            await existing.save()

    for attribute, (wrong, correct) in _PERSONAL_DETAILS_CORRECTIONS.items():
        row = await PersonalDetails.get(ATTRIBUTE_IDS[attribute])
        if row is not None and row.value == wrong:
            row.value = correct
            await row.save()


async def _backfill_order_dates() -> None:
    # `date` is a required field on PurchaseOrders/SalesOrders, but any rows
    # inserted before that field existed won't have it — Beanie would raise a
    # validation error the moment such a row is loaded through the ODM. Patch
    # them directly via the raw collection (bypassing Document validation) so
    # they still load once the field becomes required.
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    db = get_db()
    await db["purchase_orders"].update_many({"date": {"$exists": False}}, {"$set": {"date": now}})
    await db["sales_orders"].update_many({"date": {"$exists": False}}, {"$set": {"date": now}})


async def _backfill_product_delete_flag() -> None:
    # `is_deleted` was added to ProductDetails after products were already in
    # the collection, and those rows simply don't have the field. Beanie
    # itself is fine with that (the model defaults it to False), but Mongo is
    # not: an {"is_deleted": false} filter does NOT match a document where the
    # key is absent, so every such product would silently vanish from the
    # storefront the moment get_public_products started filtering on it.
    # Writing the default in once is cheaper than teaching every query to
    # spell the condition as {"$ne": true}.
    db = get_db()
    await db["product_details"].update_many({"is_deleted": {"$exists": False}}, {"$set": {"is_deleted": False}})


async def _backfill_product_unbilled_flag() -> None:
    # Same problem as _backfill_product_delete_flag above, and the same fix.
    # `is_unbilled` was added to ProductDetails long after products existed,
    # and Mongo does not match {"is_unbilled": false} against a document
    # missing the key — so get_public_products, which filters on exactly
    # that, would empty the storefront of every product predating the field.
    db = get_db()
    await db["product_details"].update_many({"is_unbilled": {"$exists": False}}, {"$set": {"is_unbilled": False}})


async def _backfill_purchase_order_tax_kind() -> None:
    # `tax_kind` was added to PurchaseOrders when the GST rate moved onto the
    # line items (see PurchaseSummary.gst_perc): the rate is per line now, so
    # the order itself only says which heads carry it. Existing orders
    # recorded that implicitly, in whichever of their percentage fields was
    # non-zero, so it can be read straight back out of them.
    #
    # Orders with no percentages at all (zero-rated) are deliberately left
    # None — every amount is 0 either way, and services/purchase_invoices.py
    # already falls back to the two parties' states for those.
    db = get_db()
    await db["purchase_orders"].update_many(
        {"tax_kind": {"$exists": False}, "igst_perc": {"$gt": 0}},
        {"$set": {"tax_kind": TaxKind.igst.value}},
    )
    await db["purchase_orders"].update_many(
        {
            "tax_kind": {"$exists": False},
            "$or": [{"sgst_perc": {"$gt": 0}}, {"cgst_perc": {"$gt": 0}}],
        },
        {"$set": {"tax_kind": TaxKind.cgst_sgst.value}},
    )


async def _backfill_purchase_summary_gst() -> None:
    # Line items written before PurchaseSummary.gst_perc existed carry no
    # rate of their own; their order's header rate is the one that applied to
    # every line, so copying it down leaves those orders costing exactly what
    # they always did.
    #
    # Done here rather than left to the model default because that default is
    # 0.0 — a line silently taxed at nothing, which the purchase invoice PDF
    # and the accounts input tax would both then report as real.
    db = get_db()
    orders = (
        await db["purchase_orders"]
        .find({}, {"_id": 1, "sgst_perc": 1, "cgst_perc": 1, "igst_perc": 1})
        .to_list(length=None)
    )
    rate_by_order_id = {
        order["_id"]: (order.get("sgst_perc") or 0) + (order.get("cgst_perc") or 0) + (order.get("igst_perc") or 0)
        for order in orders
    }

    stale = await db["purchase_summary"].find({"gst_perc": {"$exists": False}}, {"_id": 1, "purchase_order_id": 1}).to_list(length=None)
    for row in stale:
        await db["purchase_summary"].update_one(
            {"_id": row["_id"]},
            {"$set": {"gst_perc": float(rate_by_order_id.get(row.get("purchase_order_id"), 0.0))}},
        )


async def _backfill_expense_dates() -> None:
    # `date` was added to ExpenseDetails after the first expenses were
    # entered; before it, created_at was the only date a row carried and the
    # overview bucketed by that. Copying it across (at midnight) keeps those
    # rows in the month they were already reported under.
    db = get_db()
    stale = (
        await db["expense_details"]
        .find({"date": {"$exists": False}}, {"_id": 1, "created_at": 1})
        .to_list(length=None)
    )
    for row in stale:
        created_at = row.get("created_at") or datetime.now(timezone.utc).replace(tzinfo=None)
        await db["expense_details"].update_one(
            {"_id": row["_id"]},
            {"$set": {"date": datetime.combine(created_at.date(), datetime.min.time())}},
        )


async def _backfill_inventory_history_transaction_date() -> None:
    # `transaction_date` was added to InventoryHistory so the inventory
    # history tab could show when the stock actually moved instead of when
    # the order happened to be entered (created_at). Rows written before it
    # existed have no such field, and Beanie would refuse to load them once
    # it became required — so each one takes the date off its own parent
    # order, which is exactly the value it would have been written with.
    #
    # A row whose parent order has since been deleted keeps its created_at as
    # the closest thing to the truth that survives.
    db = get_db()
    stale = (
        await db["inventory_history"]
        .find(
            {"transaction_date": {"$exists": False}},
            {"_id": 1, "created_at": 1, "purchase_order_id": 1, "unbilled_purchase_order_id": 1, "sales_order_id": 1},
        )
        .to_list(length=None)
    )
    if not stale:
        return

    # One read per parent collection rather than one per row: the ledger has
    # a row for every line item of every order ever placed.
    dates_by_collection = {}
    for collection in ("purchase_orders", "unbilled_purchase_orders", "sales_orders"):
        orders = await db[collection].find({}, {"_id": 1, "date": 1}).to_list(length=None)
        dates_by_collection[collection] = {order["_id"]: order.get("date") for order in orders}

    for row in stale:
        parents = (
            ("purchase_orders", row.get("purchase_order_id")),
            ("unbilled_purchase_orders", row.get("unbilled_purchase_order_id")),
            ("sales_orders", row.get("sales_order_id")),
        )
        transaction_date = next(
            (
                dates_by_collection[collection][order_id]
                for collection, order_id in parents
                if order_id is not None and dates_by_collection[collection].get(order_id) is not None
            ),
            row.get("created_at"),
        )
        await db["inventory_history"].update_one(
            {"_id": row["_id"]}, {"$set": {"transaction_date": transaction_date}}
        )


async def _backfill_customer_points_lots() -> None:
    # Points used to be a single number on CustomerDetails with no expiry.
    # Now every point belongs to a lot that expires (see
    # models/customer_points_lot.py), so any balance still sitting on the old
    # field is moved into a lot of its own — given the standard three weeks
    # from the day it moves, the same as points added by hand — and the old
    # field is zeroed, which is what keeps this from running twice.
    from app.models import PointsSource
    from app.services.customer_points import default_expiry, grant_points

    db = get_db()
    legacy = await db["customer_details"].find({"points": {"$gt": 0}}, {"_id": 1, "points": 1}).to_list(length=None)
    for row in legacy:
        await grant_points(
            row["_id"],
            int(row["points"]),
            default_expiry(),
            PointsSource.opening_balance,
            note="Balance carried over from before points expired",
        )
        await db["customer_details"].update_one({"_id": row["_id"]}, {"$set": {"points": 0}})


# Every Beanie document model, registered with init_beanie at startup and
# again after a restore (see reinitialize_after_restore below).
DOCUMENT_MODELS = [
    User,
    UserIdCounter,
    Role,
    RoleIdCounter,
    CustomerDetails,
    CustomerIdCounter,
    CustomerPocDetails,
    CustomerPocIdCounter,
    CustomerPointsLot,
    CustomerPointsLotIdCounter,
    VendorDetails,
    VendorIdCounter,
    VendorPocDetails,
    VendorPocIdCounter,
    ProductDetails,
    ProductIdCounter,
    ProductImageDetails,
    ProductImageIdCounter,
    ProductInquiry,
    ProductInquiryIdCounter,
    Inventory,
    InventoryIdCounter,
    InventoryHistory,
    InventoryHistoryIdCounter,
    PurchaseOrders,
    PurchaseOrderIdCounter,
    PurchaseSummary,
    PurchaseSummaryIdCounter,
    OrderStatusMaster,
    OrderNoCounterMaster,
    SalesOrders,
    SalesOrderIdCounter,
    SalesSummary,
    SalesSummaryIdCounter,
    SalesOrderCosting,
    SalesOrderCostingIdCounter,
    InvoiceNoCounterMaster,
    InvoiceDetails,
    InvoiceIdCounter,
    StandardInvoiceNoCounterMaster,
    ProformaInvoiceNoCounterMaster,
    ProformaInvoiceSummary,
    ProformaInvoiceSummaryIdCounter,
    PurchaseInvoiceDetails,
    PurchaseInvoiceIdCounter,
    PurchaseInvoiceNoCounterMaster,
    PrintingPurchaseOrders,
    PrintingPurchaseOrderIdCounter,
    PrintingPurchaseSummary,
    PrintingPurchaseSummaryIdCounter,
    PrintingPurchaseInvoiceDetails,
    PrintingPurchaseInvoiceIdCounter,
    PrintingPurchaseInvoiceNoCounterMaster,
    UnbilledPurchaseOrders,
    UnbilledPurchaseOrderIdCounter,
    UnbilledPurchaseSummary,
    UnbilledPurchaseSummaryIdCounter,
    Category,
    CategoryIdCounter,
    PersonalDetails,
    CatalogueDetails,
    CatalogueIdCounter,
    CatalogueImageDetails,
    CatalogueImageIdCounter,
    PriceListDetails,
    PriceListIdCounter,
    InquiryFormNode,
    InquiryFormNodeIdCounter,
    InquiryFormSubmission,
    InquiryFormSubmissionIdCounter,
    QuotationNoCounterMaster,
    QuotationDetails,
    QuotationIdCounter,
    QuotationSummary,
    QuotationSummaryIdCounter,
    LetterDetails,
    LetterIdCounter,
    ExpenseDetails,
    ExpenseIdCounter,
    DatabaseContact,
    DatabaseContactIdCounter,
    EmailTemplate,
    EmailTemplateIdCounter,
    EmailAttachment,
    EmailAttachmentIdCounter,
    EmailSend,
    EmailSendIdCounter,
    EmailSettings,
    Campaign,
    CampaignIdCounter,
    CampaignLead,
    CampaignLeadIdCounter,
    Inquiry,
    InquiryIdCounter,
    WorkStory,
    WorkStoryIdCounter,
    WorkGroup,
    WorkGroupIdCounter,
    TrackingLink,
    LeaveRequest,
    LeaveRequestIdCounter,
    CompanyHoliday,
    CompanyHolidayIdCounter,
    Employee,
    EmployeeIdCounter,
    SalaryDisbursement,
    SalaryDisbursementIdCounter,
    PushSettings,
    PushSubscription,
    Ticket,
    TicketIdCounter,
    TicketMessage,
    TicketMessageIdCounter,
    Notification,
    NotificationIdCounter,
    NotificationRead,
    HolidayEvent,
    HolidayEventIdCounter,
]


async def _run_seeds_and_backfills() -> None:
    await _seed_system_role()
    await _backfill_admin_role_ids()
    await _seed_order_statuses()
    await _seed_personal_details()
    await _seed_holiday_events()
    await _backfill_order_dates()
    await _backfill_product_delete_flag()
    await _backfill_product_unbilled_flag()
    await _backfill_purchase_order_tax_kind()
    await _backfill_purchase_summary_gst()
    await _backfill_inventory_history_transaction_date()
    await _backfill_expense_dates()
    await _backfill_customer_points_lots()


async def connect_to_mongo() -> None:
    global client
    client = AsyncMongoClient(settings.mongodb_uri)
    await init_beanie(database=client[settings.mongodb_db_name], document_models=DOCUMENT_MODELS)
    await _run_seeds_and_backfills()

    from app.services.restore_epoch import load_restore_epoch

    await load_restore_epoch()


async def reinitialize_after_restore() -> None:
    """Bring freshly restored data up to what this code expects.

    The same steps a deploy plus a restart would take, in the same order:
    pending data migrations first (the deploy step — a backup from an older
    release still holds the old shapes), then init_beanie, which recreates
    any index this code defines that the backup predates, then the startup
    seeds and backfills.
    """
    from app.services.backup import apply_pending_migrations

    await apply_pending_migrations(get_db())
    await init_beanie(database=get_db(), document_models=DOCUMENT_MODELS)
    await _run_seeds_and_backfills()


async def close_mongo_connection() -> None:
    global client
    if client is not None:
        await client.close()
        client = None
