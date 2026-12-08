"use client";

// ---------------------------------------------------------------------------
// <InvoicesTab> — the Sales Invoices half of /admin/invoices
// ---------------------------------------------------------------------------
// Mirrors sales-orders-tab.tsx, plus an inner Standard/Proforma view toggle
// (same .viewToggle pattern as invoices-page-client.tsx/orders-page-client.tsx)
// filtering the one GET /admin/get_invoice_details list client-side by
// invoice.type. Both views support "+ New invoice", opening the popup in
// "add" mode; double-clicking a row opens it in "edit" mode. Standard saves
// through invoice-form-modal.tsx (POSTs to create_new_invoice/
// update_invoice_details); Proforma saves through
// proforma-invoice-form-modal.tsx (its own line items, POSTs to
// create_new_proforma_invoice/update_proforma_invoice_details) — both in
// backend/app/api/routes/invoices.py.
//
// "Company details" opens personal-details-modal.tsx — the seller/bank/terms
// info baked onto every generated PDF (backend/app/services/invoice_pdf.py,
// proforma_invoice_pdf.py), stored in the #personal_details EAV table
// (lib/personal-details.ts).
//
// The "Customer" header carries the same multiselect filter as the sales
// orders table (components/admin/column-filter-dropdown.tsx), labelled name
// plus department. Its options come from the current Standard/Proforma view
// only, and switching views clears it. The Standard view's "Status" header
// has the same dropdown for Paid/Unpaid/Cancelled, cleared the same way.
//
// The Standard view also has an All / Issued / Draft toggle (InvoiceState).
// A draft has no number yet and no payment state — nothing is owed on it
// until it is issued from its form — so its row shows "Draft" in place of
// the Status dropdown.
//
// Cancelled invoices (isDeleted) stay listed so no number in the series goes
// unexplained. Payment no longer applies to them, so they show a plain
// "Cancelled" in place of the Status dropdown and the Paid on date. Their row
// opens the form read-only, with a Restore button.
import { useEffect, useState } from "react";
import { Button } from "@/components/button";
import { ColumnFilterDropdown } from "@/components/admin/column-filter-dropdown";
import { InvoiceFormModal } from "@/components/admin/invoice-form-modal";
import { ProformaInvoiceFormModal } from "@/components/admin/proforma-invoice-form-modal";
import { PersonalDetailsModal } from "@/components/admin/personal-details-modal";
import { StatusSelect } from "@/components/admin/status-select";
import {
  downloadInvoicePdf,
  downloadInvoicesZip,
  fetchInvoices,
  updateInvoiceStatus,
  type Invoice,
  type InvoiceState,
  type InvoiceStatus,
  type InvoiceType,
} from "@/lib/invoices";
import { fetchPersonalDetails } from "@/lib/personal-details";
import { fetchSalesOrders, type SalesOrder } from "@/lib/sales-orders";
import { CANCELLED_STATUS_NAME, fetchOrderStatusList } from "@/lib/order-status";
import { fetchProducts, type Product } from "@/lib/products";
import { customerLabel, fetchCustomerList, type CustomerOption } from "@/lib/customers";
import { byNewestFirst } from "@/lib/row-order";
import { fetchMyAccess } from "@/lib/access";
import styles from "@/styles/dashboard.module.css";
import { formatDate } from "@/lib/format-date";
import { nowAsDateValue } from "@/lib/datetime-input";

type ModalState = { mode: "add" } | { mode: "edit"; invoice: Invoice } | null;
type StateFilter = "all" | InvoiceState;

const STATE_FILTER_OPTIONS: readonly { value: StateFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "issued", label: "Issued" },
  { value: "draft", label: "Draft" },
];
type LoadState = "loading" | "loaded";

const STATUS_LABEL: Record<InvoiceStatus, string> = {
  unpaid: "Unpaid",
  paid: "Paid",
};

// Ochre for money still owed, green for a settled invoice — the same two
// colors the client's own invoices screen uses for this field (see
// components/customer/invoices-page-client.tsx), so a status doesn't change
// meaning between the two sides of the same document.
const STATUS_COLOR: Record<InvoiceStatus, string> = {
  unpaid: styles.statusUnpaid,
  paid: styles.statusPaid,
};

// Fixed, unlike the sales orders table's: payment state is an enum in the
// backend model (InvoiceStatus in backend/app/models/invoice_details.py),
// not a seeded collection.
const STATUS_OPTIONS: readonly { value: InvoiceStatus; label: string }[] = [
  { value: "unpaid", label: STATUS_LABEL.unpaid },
  { value: "paid", label: STATUS_LABEL.paid },
];

// What the row shows: cancelled isn't a payment state, and neither is draft
// (nothing is owed on one), so both sit on top of InvoiceStatus rather than
// in it. A draft therefore matches none of the Status filter's options; the
// All / Issued / Draft toggle is what picks drafts out.
type DisplayStatus = InvoiceStatus | "cancelled" | "draft";

function displayStatus(invoice: Invoice): DisplayStatus {
  if (invoice.isDeleted) return "cancelled";
  if (invoice.state === "draft") return "draft";
  return invoice.status;
}

// The "Status" header's filter. ColumnFilterDropdown works in numeric
// values, so each status is keyed by its position in this list.
const FILTER_STATUSES: readonly { value: DisplayStatus; label: string }[] = [
  ...STATUS_OPTIONS,
  { value: "cancelled", label: "Cancelled" },
];
const STATUS_FILTER_OPTIONS = FILTER_STATUSES.map((option, index) => ({ value: index, label: option.label }));

export function InvoicesTab() {
  const [invoices, setInvoices] = useState<Invoice[]>([]);
  const [salesOrders, setSalesOrders] = useState<SalesOrder[]>([]);
  // Status ids that mean "cancelled" — those orders can't be invoiced.
  const [cancelledStatusIds, setCancelledStatusIds] = useState<number[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [customers, setCustomers] = useState<CustomerOption[]>([]);
  const [personalDetails, setPersonalDetails] = useState<Record<string, string>>({});
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [modalState, setModalState] = useState<ModalState>(null);
  const [showCompanyDetails, setShowCompanyDetails] = useState(false);
  const [downloadingId, setDownloadingId] = useState<number | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [invoiceType, setInvoiceType] = useState<InvoiceType>("standard");
  // The invoice whose status dropdown is mid-save, and the reason the last
  // attempt failed.
  const [statusSavingId, setStatusSavingId] = useState<number | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [bulkFromDate, setBulkFromDate] = useState("");
  const [bulkToDate, setBulkToDate] = useState("");
  const [bulkDownloading, setBulkDownloading] = useState(false);
  const [bulkDownloadError, setBulkDownloadError] = useState<string | null>(null);
  // Customer ids ticked in the dropdown beside the "Customer" header. Empty
  // means no filter.
  const [customerFilterIds, setCustomerFilterIds] = useState<number[]>([]);
  // Indexes into FILTER_STATUSES ticked beside the "Status" header (standard
  // view only). Empty means no filter.
  const [statusFilterIndexes, setStatusFilterIndexes] = useState<number[]>([]);
  // The All / Issued / Draft toggle (standard view only).
  const [stateFilter, setStateFilter] = useState<StateFilter>("all");

  const salesOrdersById = new Map(salesOrders.map((order) => [order.id, order]));
  const customersById = new Map(customers.map((c) => [c.id, c]));
  // A standard invoice's customer comes from its first linked sales order; a
  // proforma invoice (no sales orders) carries its own custId.
  const linkedSalesOrdersOf = (invoice: Invoice) =>
    invoice.salesIds
      .map((id) => salesOrdersById.get(id))
      .filter((order): order is SalesOrder => !!order);
  const invoiceCustId = (invoice: Invoice) =>
    linkedSalesOrdersOf(invoice)[0]?.custId ?? invoice.custId ?? undefined;
  const invoicesOfType = invoices.filter((invoice) => invoice.type === invoiceType);
  // Only customers who actually have an invoice in this view, A-Z.
  const customerFilterOptions = [
    ...new Set(
      invoicesOfType.map(invoiceCustId).filter((custId): custId is number => custId !== undefined),
    ),
  ]
    .map((custId) => {
      const customer = customersById.get(custId);
      return { value: custId, label: customer ? customerLabel(customer) : `Customer #${custId}` };
    })
    .sort((a, b) => a.label.localeCompare(b.label));
  const customerFilterSet = new Set(customerFilterIds);
  const statusFilterSet = new Set(statusFilterIndexes.map((index) => FILTER_STATUSES[index].value));
  const visibleInvoices = invoicesOfType
    .filter((invoice) => {
      if (customerFilterSet.size === 0) return true;
      const custId = invoiceCustId(invoice);
      return custId !== undefined && customerFilterSet.has(custId);
    })
    .filter((invoice) => statusFilterSet.size === 0 || statusFilterSet.has(displayStatus(invoice)))
    .filter((invoice) => invoiceType !== "standard" || stateFilter === "all" || invoice.state === stateFilter)
    .sort(byNewestFirst);

  function handleInvoiceTypeChange(nextType: InvoiceType) {
    setInvoiceType(nextType);
    setCustomerFilterIds([]);
    setStatusFilterIndexes([]);
    setStateFilter("all");
  }

  function loadAll() {
    return Promise.all([
      fetchInvoices(),
      fetchSalesOrders(),
      fetchProducts(),
      fetchCustomerList(),
      fetchPersonalDetails(),
      fetchOrderStatusList(),
    ]).then(([invoiceData, salesOrderData, productData, customerData, personalData, statusData]) => {
      setInvoices(invoiceData);
      setSalesOrders(salesOrderData);
      setCancelledStatusIds(
        statusData.filter((orderStatus) => orderStatus.statusName === CANCELLED_STATUS_NAME).map((s) => s.id),
      );
      setProducts(productData);
      setCustomers(customerData);
      setPersonalDetails(personalData);
    });
  }

  // Only the built-in Administrator role may re-sync an issued invoice with
  // its sales orders (require_administrator on resync_issued_invoice).
  const [isAdministrator, setIsAdministrator] = useState(false);
  useEffect(() => {
    let cancelled = false;
    fetchMyAccess()
      .then((access) => {
        if (!cancelled) setIsAdministrator(access.sections === null);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;

    loadAll()
      .then(() => {
        if (!cancelled) setLoadState("loaded");
      })
      .catch(() => {
        // A failed fetch (e.g. the backend being unreachable) falls back to
        // an empty list rather than showing a scary error.
        if (!cancelled) setLoadState("loaded");
      });

    return () => {
      cancelled = true;
    };
  }, []);

  // Re-fetches the full list instead of upserting a client-constructed
  // invoice, since create_new_invoice/update_invoice_details only return
  // {message} — no real id to key off of (same reasoning as
  // sales-orders-tab.tsx's handleSaved).
  function handleSaved() {
    setModalState(null);
    fetchInvoices()
      .then(setInvoices)
      .catch(() => {
        // Keep showing the previous list rather than clearing it on a
        // transient refetch failure — the save itself already succeeded.
      });
  }

  // The Status column's dropdown. Applied optimistically then rolled back if
  // the backend refuses, same shape as sales-orders-tab.tsx's — though a
  // payment state has nothing behind it that can refuse on business grounds,
  // so in practice only an unreachable server or a since-voided invoice
  // brings a row back.
  //
  // Marking paid records today as the payment date (the backend picks it, so
  // the row takes the date from its reply); the "Paid on" cell then lets the
  // admin correct it. Both go through here.
  async function savePaymentState(invoice: Invoice, nextStatus: InvoiceStatus, nextPaidOn: string | null) {
    const previous = { status: invoice.status, paidOn: invoice.paidOn };
    const applyRow = (changes: Pick<Invoice, "status" | "paidOn">) =>
      setInvoices((current) =>
        current.map((row) => (row.id === invoice.id ? { ...row, ...changes } : row)),
      );

    setStatusError(null);
    setStatusSavingId(invoice.id);
    applyRow({ status: nextStatus, paidOn: nextStatus === "paid" ? (nextPaidOn ?? invoice.paidOn) : null });

    const result = await updateInvoiceStatus(invoice.id, nextStatus, nextPaidOn);

    setStatusSavingId(null);
    if ("error" in result) {
      applyRow(previous);
      setStatusError(result.error);
    } else {
      applyRow({ status: nextStatus, paidOn: result.paidOn });
    }
  }

  function handleStatusChange(invoice: Invoice, nextStatus: InvoiceStatus) {
    if (nextStatus === invoice.status) return;
    void savePaymentState(invoice, nextStatus, null);
  }

  function handlePaidOnChange(invoice: Invoice, nextPaidOn: string) {
    // A cleared field isn't a date to save — the payment date only goes
    // away by marking the invoice unpaid.
    if (!nextPaidOn || nextPaidOn === invoice.paidOn) return;
    void savePaymentState(invoice, "paid", nextPaidOn);
  }

  function handleCompanyDetailsSaved() {
    setShowCompanyDetails(false);
    fetchPersonalDetails()
      .then(setPersonalDetails)
      .catch(() => {});
  }

  // "add" mode has no invoice yet to read a type off, so it falls back to
  // whichever view (Standard/Proforma) the "+ New invoice" button was
  // clicked from.
  const modalInvoiceType: InvoiceType | null = modalState
    ? modalState.mode === "edit"
      ? modalState.invoice.type
      : invoiceType
    : null;

  async function handleDownload(invoice: Invoice) {
    setDownloadError(null);
    setDownloadingId(invoice.id);
    try {
      await downloadInvoicePdf(invoice.id, invoice.invoiceNoDisplay);
    } catch {
      setDownloadError(`Couldn't generate the PDF for invoice ${invoice.invoiceNoDisplay}.`);
    } finally {
      setDownloadingId(null);
    }
  }

  async function handleBulkDownload() {
    setBulkDownloadError(null);
    setBulkDownloading(true);
    try {
      await downloadInvoicesZip(bulkFromDate, bulkToDate);
    } catch (err) {
      setBulkDownloadError(err instanceof Error ? err.message : "Couldn't generate the invoices zip.");
    } finally {
      setBulkDownloading(false);
    }
  }

  return (
    <>
      <div className={styles.invoicesToolbar}>
        <div className={styles.invoicesToolbarActions}>
          <div className={styles.viewToggle} role="tablist" aria-label="Invoice type">
            <button
              type="button"
              role="tab"
              aria-selected={invoiceType === "standard"}
              onClick={() => handleInvoiceTypeChange("standard")}
              className={`${styles.viewToggleButton} ${invoiceType === "standard" ? styles.viewToggleButtonActive : ""}`}
            >
              Standard
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={invoiceType === "proforma"}
              onClick={() => handleInvoiceTypeChange("proforma")}
              className={`${styles.viewToggleButton} ${invoiceType === "proforma" ? styles.viewToggleButtonActive : ""}`}
            >
              Proforma
            </button>
          </div>
          {invoiceType === "standard" && (
            <div className={styles.viewToggle} role="tablist" aria-label="Show invoices">
              {STATE_FILTER_OPTIONS.map((option) => (
                <button
                  key={option.value}
                  type="button"
                  role="tab"
                  aria-selected={stateFilter === option.value}
                  onClick={() => setStateFilter(option.value)}
                  className={`${styles.viewToggleButton} ${stateFilter === option.value ? styles.viewToggleButtonActive : ""}`}
                >
                  {option.label}
                </button>
              ))}
            </div>
          )}
        </div>
        <div className={styles.invoicesToolbarActions}>
          {invoiceType === "standard" && (
            <div className={`${styles.invoicesFilterRow} ${styles.invoicesToolbarFilters}`}>
              <div className={styles.invoicesFilterField}>
                <label htmlFor="bulkFromDate" className={styles.formLabel}>
                  From
                </label>
                <input
                  id="bulkFromDate"
                  type="date"
                  value={bulkFromDate}
                  onChange={(e) => setBulkFromDate(e.target.value)}
                  className={styles.formInput}
                />
              </div>
              <div className={styles.invoicesFilterField}>
                <label htmlFor="bulkToDate" className={styles.formLabel}>
                  To
                </label>
                <input
                  id="bulkToDate"
                  type="date"
                  value={bulkToDate}
                  onChange={(e) => setBulkToDate(e.target.value)}
                  className={styles.formInput}
                />
              </div>
              <Button
                type="button"
                variant="secondary"
                onClick={() => void handleBulkDownload()}
                disabled={!bulkFromDate || !bulkToDate || bulkDownloading}
              >
                {bulkDownloading ? "Preparing…" : "Download all"}
              </Button>
            </div>
          )}
          <Button type="button" variant="tertiary" onClick={() => setShowCompanyDetails(true)}>
            Company details
          </Button>
          <Button type="button" variant="primary" onClick={() => setModalState({ mode: "add" })}>
            + New invoice
          </Button>
        </div>
      </div>

      {downloadError && (
        <p role="alert" aria-live="polite" className={styles.formError}>
          {downloadError}
        </p>
      )}

      {statusError && (
        <p role="alert" aria-live="polite" className={styles.formError}>
          {statusError}
        </p>
      )}

      {bulkDownloadError && (
        <p role="alert" aria-live="polite" className={styles.formError}>
          {bulkDownloadError}
        </p>
      )}

      <div className={styles.tableWrap}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th className={styles.tableHeadCell}>S.No</th>
              <th className={styles.tableHeadCell}>Invoice no.</th>
              <th className={styles.tableHeadCell}>Date</th>
              {invoiceType === "standard" && <th className={styles.tableHeadCell}>Sales order</th>}
              <th className={styles.tableHeadCell}>
                <span className={styles.tableHeadControls}>
                  Customer
                  <ColumnFilterDropdown
                    label="Filter by customer"
                    searchPlaceholder="Search customers…"
                    emptyMessage="No customers match."
                    options={customerFilterOptions}
                    selectedValues={customerFilterIds}
                    onChange={setCustomerFilterIds}
                  />
                </span>
              </th>
              {invoiceType === "proforma" && <th className={styles.tableHeadCell}>Due date</th>}
              {invoiceType === "standard" && (
                <th className={styles.tableHeadCell}>
                  <span className={styles.tableHeadControls}>
                    Status
                    <ColumnFilterDropdown
                      label="Filter by status"
                      searchPlaceholder="Search statuses…"
                      emptyMessage="No statuses match."
                      options={STATUS_FILTER_OPTIONS}
                      selectedValues={statusFilterIndexes}
                      onChange={setStatusFilterIndexes}
                    />
                  </span>
                </th>
              )}
              {invoiceType === "standard" && <th className={styles.tableHeadCell}>Paid on</th>}
              <th className={styles.tableHeadCell}>Amount</th>
              <th className={styles.tableHeadCell}>PDF</th>
            </tr>
          </thead>
          <tbody>
            {visibleInvoices.map((invoice, index) => {
              const linkedSalesOrders = linkedSalesOrdersOf(invoice);
              const custId = invoiceCustId(invoice);
              const customerName = custId !== undefined ? customersById.get(custId)?.name : undefined;
              return (
                <tr
                  key={invoice.id || `${invoice.invoiceNo}-${index}`}
                  onDoubleClick={() => setModalState({ mode: "edit", invoice })}
                  className={styles.tableRow}
                >
                  <td className={styles.tableCell}>{visibleInvoices.length - index}</td>
                  <td className={`${styles.tableCell} ${styles.tableCellPrimary}`}>
                    {invoice.invoiceNoDisplay}
                    {invoice.billing === "partial" && (
                      <span
                        className={styles.partialBadge}
                        title={
                          invoice.partialAmount !== null
                            ? "Advance of a fixed amount"
                            : `Advance of ${invoice.partialPercent}% of the order value`
                        }
                      >
                        Partial
                      </span>
                    )}
                    {invoice.state === "draft" && !invoice.isDeleted && (
                      <span className={styles.draftBadge} title="Not issued yet — open it to edit or issue">
                        Draft
                      </span>
                    )}
                    {invoice.isDeleted && <span className={styles.cancelledBadge}>Cancelled</span>}
                    {invoice.ordersChanged && (
                      <span
                        className={styles.inactiveBadge}
                        title="A sales order on this invoice was edited after it was issued. An Administrator can update it from the invoice."
                      >
                        SO changed
                      </span>
                    )}
                  </td>
                  <td className={styles.tableCell}>{formatDate(invoice.date)}</td>
                  {invoiceType === "standard" && (
                    <td className={styles.tableCell}>
                      {linkedSalesOrders.length > 0
                        ? linkedSalesOrders.map((order) => `SO-${order.orderNo}`).join(", ")
                        : "—"}
                    </td>
                  )}
                  <td className={styles.tableCell}>{customerName ?? "—"}</td>
                  {invoiceType === "proforma" && (
                    <td className={styles.tableCell}>{formatDate(invoice.dueDate)}</td>
                  )}
                  {/* Standard invoices only: a proforma invoice carries a
                      due date rather than a payment state, and the backend
                      refuses to set one on it. */}
                  {invoiceType === "standard" &&
                    (invoice.isDeleted ? (
                      <td className={`${styles.tableCell} ${styles.statusText} ${styles.statusCancelled}`}>
                        Cancelled
                      </td>
                    ) : invoice.state === "draft" ? (
                      <td className={`${styles.tableCell} ${styles.statusText} ${styles.statusDraft}`}>Draft</td>
                    ) : (
                      <td className={`${styles.tableCell} ${styles.statusText} ${STATUS_COLOR[invoice.status]}`}>
                        <StatusSelect
                          value={invoice.status}
                          options={STATUS_OPTIONS}
                          label={`Payment status for invoice ${invoice.invoiceNoDisplay}`}
                          disabled={statusSavingId === invoice.id}
                          onChange={(nextStatus) => handleStatusChange(invoice, nextStatus)}
                        />
                      </td>
                    ))}
                  {invoiceType === "standard" && (
                    <td className={styles.tableCell}>
                      {displayStatus(invoice) === "paid" ? (
                        <input
                          type="date"
                          value={invoice.paidOn ?? ""}
                          max={nowAsDateValue()}
                          disabled={statusSavingId === invoice.id}
                          onChange={(e) => handlePaidOnChange(invoice, e.target.value)}
                          // The row opens the edit form on double-click;
                          // working the date picker mustn't.
                          onDoubleClick={(e) => e.stopPropagation()}
                          aria-label={`Payment date for invoice ${invoice.invoiceNoDisplay}`}
                          className={`${styles.formInput} ${styles.paidOnInput}`}
                        />
                      ) : (
                        "—"
                      )}
                    </td>
                  )}
                  <td className={styles.tableCell}>₹{invoice.totalAmountAfterTax.toFixed(2)}</td>
                  <td className={styles.tableCell}>
                    <button
                      type="button"
                      onClick={(event) => {
                        event.stopPropagation();
                        void handleDownload(invoice);
                      }}
                      disabled={downloadingId === invoice.id}
                      className={styles.triggerButtonBase}
                    >
                      {downloadingId === invoice.id ? "Generating…" : "Download"}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {loadState === "loading" && <p className={styles.pageSubtext}>Loading invoices…</p>}
        {loadState === "loaded" && visibleInvoices.length === 0 && (
          <p className={styles.pageSubtext}>
            {customerFilterIds.length > 0 || statusFilterIndexes.length > 0 || stateFilter !== "all"
              ? "No invoices match the selected filters."
              : invoiceType === "standard"
                ? "No invoices raised yet."
                : "No proforma invoices raised yet."}
          </p>
        )}
      </div>

      {modalState && modalInvoiceType === "standard" && (
        <InvoiceFormModal
          mode={modalState.mode}
          initialInvoice={modalState.mode === "edit" ? modalState.invoice : undefined}
          salesOrders={salesOrders}
          cancelledStatusIds={cancelledStatusIds}
          invoices={invoices}
          customers={customers}
          canResync={isAdministrator}
          onClose={() => setModalState(null)}
          onSaved={handleSaved}
        />
      )}

      {modalState && modalInvoiceType === "proforma" && (
        <ProformaInvoiceFormModal
          mode={modalState.mode}
          initialInvoice={modalState.mode === "edit" ? modalState.invoice : undefined}
          customers={customers}
          products={products}
          onClose={() => setModalState(null)}
          onSaved={handleSaved}
        />
      )}

      {showCompanyDetails && (
        <PersonalDetailsModal
          initialValues={personalDetails}
          onClose={() => setShowCompanyDetails(false)}
          onSaved={handleCompanyDetailsSaved}
        />
      )}
    </>
  );
}
