# Models package: database document/schema models, one per MongoDB collection.
from app.models.campaign import Campaign
from app.models.campaign_id_counter import CampaignIdCounter
from app.models.campaign_lead import CampaignLead, CampaignLeadStatus
from app.models.campaign_lead_id_counter import CampaignLeadIdCounter
from app.models.catalogue_details import CatalogueDetails
from app.models.catalogue_id_counter import CatalogueIdCounter
from app.models.catalogue_image_details import CatalogueImageDetails
from app.models.catalogue_image_id_counter import CatalogueImageIdCounter
from app.models.category import Category
from app.models.category_id_counter import CategoryIdCounter
from app.models.customer_details import CustomerDetails
from app.models.customer_id_counter import CustomerIdCounter
from app.models.customer_poc_details import CustomerPocDetails
from app.models.customer_poc_id_counter import CustomerPocIdCounter
from app.models.customer_points_lot import CustomerPointsLot, PointsSource
from app.models.customer_points_lot_id_counter import CustomerPointsLotIdCounter
from app.models.database_contact import (
    ContactType,
    DatabaseContact,
    LeadSource,
    LeadStatus,
    OutreachChannel,
    SdStatus,
    VendorPerson,
)
from app.models.database_contact_id_counter import DatabaseContactIdCounter
from app.models.email_attachment import EmailAttachment
from app.models.email_attachment_id_counter import EmailAttachmentIdCounter
from app.models.email_send import EmailRecipient, EmailSend, EmailSendStatus, RecipientStatus
from app.models.email_send_id_counter import EmailSendIdCounter
from app.models.email_settings import EmailSettings
from app.models.email_template import EmailAudience, EmailTemplate, TemplateAttachment
from app.models.email_template_id_counter import EmailTemplateIdCounter
from app.models.expense_details import ExpenseDetails, ExpenseStatus
from app.models.expense_id_counter import ExpenseIdCounter
from app.models.inquiry_form_node import InquiryFormNode
from app.models.inquiry_form_node_id_counter import InquiryFormNodeIdCounter
from app.models.inquiry_form_submission import InquiryFormSubmission, SelectedInquiryFormNode
from app.models.inquiry_form_submission_id_counter import InquiryFormSubmissionIdCounter
from app.models.holiday_event import HolidayEvent
from app.models.holiday_event_id_counter import HolidayEventIdCounter
from app.models.inventory import Inventory
from app.models.inventory_history import InventoryHistory
from app.models.inventory_history_id_counter import InventoryHistoryIdCounter
from app.models.inventory_id_counter import InventoryIdCounter
from app.models.invoice_details import (
    NOT_DRAFT,
    InvoiceBilling,
    InvoiceDetails,
    InvoiceState,
    InvoiceStatus,
    InvoiceType,
    IssuedInvoiceLine,
    IssuedInvoiceParty,
    OnlineOrOffline,
)
from app.models.invoice_id_counter import InvoiceIdCounter
from app.models.invoice_no_counter_master import InvoiceNoCounterMaster
from app.models.notification import Notification
from app.models.notification_id_counter import NotificationIdCounter
from app.models.notification_read import NotificationRead
from app.models.order_no_counter_master import OrderNoCounterMaster
from app.models.order_status_master import OrderStatusMaster
from app.models.personal_details import PersonalDetails
from app.models.letter_details import LetterDetails
from app.models.letter_id_counter import LetterIdCounter
from app.models.price_list_details import PriceListDetails
from app.models.price_list_id_counter import PriceListIdCounter
from app.models.printing_purchase_invoice_details import PrintingPurchaseInvoiceDetails
from app.models.printing_purchase_invoice_id_counter import PrintingPurchaseInvoiceIdCounter
from app.models.printing_purchase_invoice_no_counter_master import PrintingPurchaseInvoiceNoCounterMaster
from app.models.printing_purchase_order_id_counter import PrintingPurchaseOrderIdCounter
from app.models.printing_purchase_orders import PrintingPurchaseOrders
from app.models.printing_purchase_summary import PrintingPurchaseSummary
from app.models.printing_purchase_summary_id_counter import PrintingPurchaseSummaryIdCounter
from app.models.product_details import ProductDetails
from app.models.product_id_counter import ProductIdCounter
from app.models.product_image_details import ProductImageDetails
from app.models.product_image_id_counter import ProductImageIdCounter
from app.models.product_inquiry import ProductInquiry, ProductInquiryItem
from app.models.product_inquiry_id_counter import ProductInquiryIdCounter
from app.models.proforma_invoice_no_counter_master import ProformaInvoiceNoCounterMaster
from app.models.proforma_invoice_summary import ProformaInvoiceSummary
from app.models.proforma_invoice_summary_id_counter import ProformaInvoiceSummaryIdCounter
from app.models.purchase_invoice_details import PurchaseInvoiceDetails
from app.models.purchase_invoice_id_counter import PurchaseInvoiceIdCounter
from app.models.purchase_invoice_no_counter_master import PurchaseInvoiceNoCounterMaster
from app.models.purchase_order_id_counter import PurchaseOrderIdCounter
from app.models.purchase_orders import PurchaseOrders
from app.models.purchase_summary import PurchaseSummary
from app.models.purchase_summary_id_counter import PurchaseSummaryIdCounter
from app.models.quotation_details import QuotationDetails, QuotationStatus
from app.models.quotation_id_counter import QuotationIdCounter
from app.models.quotation_no_counter_master import QuotationNoCounterMaster
from app.models.quotation_summary import QuotationSummary
from app.models.quotation_summary_id_counter import QuotationSummaryIdCounter
from app.models.role import SYSTEM_ROLE_ID, Role, Section
from app.models.role_id_counter import RoleIdCounter
from app.models.sales_order_costing import PrintingCost, SalesOrderCosting
from app.models.sales_order_costing_id_counter import SalesOrderCostingIdCounter
from app.models.sales_order_id_counter import SalesOrderIdCounter
from app.models.sales_orders import PointsAllocation, SalesOrders
from app.models.sales_summary import SalesSummary
from app.models.sales_summary_id_counter import SalesSummaryIdCounter
from app.models.standard_invoice_no_counter_master import StandardInvoiceNoCounterMaster
from app.models.inquiry import Inquiry, InquiryItemType, InquiryStatus, InquiryStep
from app.models.inquiry_id_counter import InquiryIdCounter
from app.models.ticket import Ticket, TicketSide, TicketStatus
from app.models.work_story import WorkStatus, WorkStory, WorkTask
from app.models.push_settings import PushSettings
from app.models.push_subscription import PushSubscription
from app.models.work_story_id_counter import WorkStoryIdCounter
from app.models.work_group import WorkGroup
from app.models.tracking_link import TrackingLink, TrackingSnapshot, TrackingState
from app.models.company_holiday import CompanyHoliday
from app.models.company_holiday_id_counter import CompanyHolidayIdCounter
from app.models.employee import Employee, PayLine
from app.models.employee_id_counter import EmployeeIdCounter
from app.models.leave_request import APPLICABLE_LEAVE_TYPES, LeaveRequest, LeaveStatus, LeaveType
from app.models.salary_disbursement import SalaryDisbursement
from app.models.salary_disbursement_id_counter import SalaryDisbursementIdCounter
from app.models.leave_request_id_counter import LeaveRequestIdCounter
from app.models.work_group_id_counter import WorkGroupIdCounter
from app.models.ticket_id_counter import TicketIdCounter
from app.models.ticket_message import TicketMessage, TicketMessageKind
from app.models.ticket_message_id_counter import TicketMessageIdCounter
from app.models.unbilled_purchase_order_id_counter import UnbilledPurchaseOrderIdCounter
from app.models.unbilled_purchase_orders import UnbilledPurchaseOrders
from app.models.unbilled_purchase_summary import UnbilledPurchaseSummary
from app.models.unbilled_purchase_summary_id_counter import UnbilledPurchaseSummaryIdCounter
from app.models.user import User, UserRole
from app.models.user_id_counter import UserIdCounter
from app.models.vendor_details import VendorDetails
from app.models.vendor_id_counter import VendorIdCounter
from app.models.vendor_poc_details import VendorPocDetails
from app.models.vendor_poc_id_counter import VendorPocIdCounter

__all__ = [
    "HolidayEvent",
    "HolidayEventIdCounter",
    "Campaign",
    "CampaignIdCounter",
    "CampaignLead",
    "CampaignLeadIdCounter",
    "CampaignLeadStatus",
    "CatalogueDetails",
    "CatalogueIdCounter",
    "CatalogueImageDetails",
    "CatalogueImageIdCounter",
    "Category",
    "CategoryIdCounter",
    "CustomerDetails",
    "CustomerIdCounter",
    "CustomerPocDetails",
    "CustomerPocIdCounter",
    "CustomerPointsLot",
    "CustomerPointsLotIdCounter",
    "PointsSource",
    "ContactType",
    "LeadStatus",
    "SdStatus",
    "LeadSource",
    "OutreachChannel",
    "DatabaseContact",
    "DatabaseContactIdCounter",
    "VendorPerson",
    "EmailAttachment",
    "EmailAttachmentIdCounter",
    "EmailAudience",
    "EmailRecipient",
    "EmailSend",
    "EmailSendIdCounter",
    "EmailSendStatus",
    "EmailSettings",
    "EmailTemplate",
    "EmailTemplateIdCounter",
    "RecipientStatus",
    "TemplateAttachment",
    "InquiryFormNode",
    "InquiryFormNodeIdCounter",
    "InquiryFormSubmission",
    "SelectedInquiryFormNode",
    "InquiryFormSubmissionIdCounter",
    "Inventory",
    "InventoryHistory",
    "InventoryHistoryIdCounter",
    "InventoryIdCounter",
    "InvoiceDetails",
    "InvoiceStatus",
    "InvoiceType",
    "InvoiceBilling",
    "InvoiceState",
    "IssuedInvoiceLine",
    "IssuedInvoiceParty",
    "NOT_DRAFT",
    "OnlineOrOffline",
    "InvoiceIdCounter",
    "InvoiceNoCounterMaster",
    "Notification",
    "NotificationIdCounter",
    "NotificationRead",
    "OrderNoCounterMaster",
    "OrderStatusMaster",
    "PersonalDetails",
    "PriceListDetails",
    "PriceListIdCounter",
    "PrintingPurchaseInvoiceDetails",
    "PrintingPurchaseInvoiceIdCounter",
    "PrintingPurchaseInvoiceNoCounterMaster",
    "PrintingPurchaseOrderIdCounter",
    "PrintingPurchaseOrders",
    "PrintingPurchaseSummary",
    "PrintingPurchaseSummaryIdCounter",
    "ProductDetails",
    "ProductIdCounter",
    "ProductImageDetails",
    "ProductImageIdCounter",
    "ProductInquiry",
    "ProductInquiryItem",
    "ProductInquiryIdCounter",
    "ProformaInvoiceNoCounterMaster",
    "ProformaInvoiceSummary",
    "ProformaInvoiceSummaryIdCounter",
    "PurchaseInvoiceDetails",
    "PurchaseInvoiceIdCounter",
    "PurchaseInvoiceNoCounterMaster",
    "PurchaseOrderIdCounter",
    "PurchaseOrders",
    "PurchaseSummary",
    "PurchaseSummaryIdCounter",
    "LetterDetails",
    "LetterIdCounter",
    "QuotationDetails",
    "QuotationStatus",
    "QuotationIdCounter",
    "QuotationNoCounterMaster",
    "QuotationSummary",
    "QuotationSummaryIdCounter",
    "Role",
    "RoleIdCounter",
    "Section",
    "SYSTEM_ROLE_ID",
    "PrintingCost",
    "SalesOrderCosting",
    "SalesOrderCostingIdCounter",
    "SalesOrderIdCounter",
    "PointsAllocation",
    "SalesOrders",
    "SalesSummary",
    "SalesSummaryIdCounter",
    "StandardInvoiceNoCounterMaster",
    "Inquiry",
    "InquiryIdCounter",
    "InquiryItemType",
    "InquiryStatus",
    "InquiryStep",
    "Ticket",
    "TicketIdCounter",
    "TicketMessage",
    "TicketMessageIdCounter",
    "TicketMessageKind",
    "TicketSide",
    "TicketStatus",
    "UnbilledPurchaseOrderIdCounter",
    "UnbilledPurchaseOrders",
    "UnbilledPurchaseSummary",
    "UnbilledPurchaseSummaryIdCounter",
    "User",
    "UserRole",
    "PushSettings",
    "PushSubscription",
    "TrackingLink",
    "LeaveRequest",
    "LeaveRequestIdCounter",
    "APPLICABLE_LEAVE_TYPES",
    "CompanyHoliday",
    "CompanyHolidayIdCounter",
    "Employee",
    "EmployeeIdCounter",
    "PayLine",
    "SalaryDisbursement",
    "SalaryDisbursementIdCounter",
    "LeaveStatus",
    "LeaveType",
    "TrackingSnapshot",
    "TrackingState",
    "WorkGroup",
    "WorkGroupIdCounter",
    "WorkStatus",
    "WorkStory",
    "WorkStoryIdCounter",
    "WorkTask",
    "UserIdCounter",
    "VendorDetails",
    "VendorIdCounter",
    "VendorPocDetails",
    "VendorPocIdCounter",
]
