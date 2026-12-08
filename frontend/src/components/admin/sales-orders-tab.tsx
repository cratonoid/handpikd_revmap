"use client";

// ---------------------------------------------------------------------------
// <SalesOrdersTab> — "Sales orders" tab on /admin/orders
// ---------------------------------------------------------------------------
// Mirrors purchase-orders-tab.tsx. GET /admin/get_sales_order_details only
// ever returns active orders — soft-deleted ones (SalesOrders.is_deleted,
// unlike PurchaseOrders) are excluded server-side so they can't be viewed.
// "+ New sales order" opens the popup in "add" mode; double-clicking an
// existing row opens it in "edit" mode, pre-filled with that row's data.
// Both modes save through the same popup
// (components/admin/sales-order-form-modal.tsx), which POSTs to
// create_new_sales_order / update_sales_order_details
// (backend/app/api/routes/sales_orders.py).
//
// The status tabs (All + one per OrderStatusMaster row) are built from
// `orderStatuses` rather than a hardcoded list, so they always match
// whatever statuses are seeded in backend/app/core/db.py. The same list
// fills the Status column's per-row dropdown, which moves one order between
// statuses without opening the form — see handleStatusChange.
//
// The "Add details" link per row opens the costing sheet at
// /admin/orders/sales/[id]/details (components/admin/
// sales-order-costing-page-client.tsx) — the per-product purchase rates,
// printing/delivery/misc costs, discount and profit behind the order. It's a
// page rather than another popup because it carries far more figures than
// the order form does. Its own click is stopped from bubbling so it doesn't
// also count towards the row's double-click-to-edit.
//
// The "Order no." header carries a sort toggle and the "Customer" header a
// multiselect filter (components/admin/column-filter-dropdown.tsx) — see
// the `orderNoSort` and `customerFilterIds` state below. Both work on the
// already-fetched array, like every other list control here.
//
// get_customer_list is used (rather than the heavier, email-keyed
// get_customer_details) because it's the only endpoint exposing a numeric
// customer id — and it returns every customer, active and deleted, so the
// table can still resolve a name for orders placed against a since-deleted
// customer (see lib/customers.ts).
//
// The Brief / Detail toggle swaps the table for the per-product cost
// breakdown (components/admin/sales-order-costing-table.tsx). The status
// pills, customer filter and order-no sort live here and apply to both
// views, so switching keeps the same orders on screen.
import { useEffect, useState } from "react";
import Link from "next/link";
import { Button } from "@/components/button";
import { ChevronDownIcon, ChevronUpIcon } from "@/components/icons";
import {
  CancelSalesOrderConfirmModal,
  cancellationAffectsInvoices,
} from "@/components/admin/cancel-sales-order-confirm-modal";
import { ColumnFilterDropdown } from "@/components/admin/column-filter-dropdown";
import { SalesOrderCostingTable } from "@/components/admin/sales-order-costing-table";
import { SalesOrderFormModal } from "@/components/admin/sales-order-form-modal";
import { StatusSelect } from "@/components/admin/status-select";
import {
  fetchSalesOrderCancellationImpact,
  fetchSalesOrders,
  NO_INVOICE_CHANGES,
  updateSalesOrderStatus,
  type InvoiceChanges,
  type SalesOrder,
  type SalesOrderCancellationImpact,
} from "@/lib/sales-orders";
import { customerLabel, fetchCustomerList, type CustomerOption } from "@/lib/customers";
import { fetchProducts, type Product } from "@/lib/products";
import { fetchPurchaseOrderList, type PurchaseOrderOption } from "@/lib/purchase-orders";
import {
  fetchUnbilledPurchaseOrderList,
  type UnbilledPurchaseOrderOption,
} from "@/lib/unbilled-purchase-orders";
import { CANCELLED_STATUS_NAME, fetchOrderStatusList, type OrderStatus } from "@/lib/order-status";
import { byNewestFirst } from "@/lib/row-order";
import styles from "@/styles/dashboard.module.css";
import { formatDate } from "@/lib/format-date";

type ModalState = { mode: "add" } | { mode: "edit"; order: SalesOrder } | null;
type LoadState = "loading" | "loaded";
type StatusFilter = "all" | number;
// The Order no. column's sort. `null` is the default newest-first order the
// other list tables use (lib/row-order.ts); the arrows beside the header
// cycle null -> asc -> desc -> null.
type OrderNoSort = "asc" | "desc" | null;
type View = "brief" | "detail";

const VIEWS: { value: View; label: string }[] = [
  { value: "brief", label: "Brief" },
  { value: "detail", label: "Detail" },
];

// Status name (lowercased) -> the color modifier for its Status cell. Keyed by
// name rather than OrderStatusMaster id so the colors survive a reseed that
// renumbers the rows. Anything not listed here — a status added to
// _ORDER_STATUS_SEED in backend/app/core/db.py without a color picked for it —
// falls through to plain .tableCell ink rather than borrowing another
// status's color.
const STATUS_COLOR_CLASSES: Record<string, string> = {
  new: styles.statusNew,
  processing: styles.statusProcessing,
  delivered: styles.statusDelivered,
  completed: styles.statusCompleted,
  cancelled: styles.statusCancelled,
};

function statusCellClassName(statusName: string | undefined) {
  const colorClass = statusName ? STATUS_COLOR_CLASSES[statusName.toLowerCase()] : undefined;
  return `${styles.tableCell} ${styles.statusText} ${colorClass ?? ""}`;
}

export function SalesOrdersTab() {
  const [orders, setOrders] = useState<SalesOrder[]>([]);
  const [customers, setCustomers] = useState<CustomerOption[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [purchaseOrders, setPurchaseOrders] = useState<PurchaseOrderOption[]>([]);
  // Its own list, not folded into the one above: billed and unbilled purchase
  // orders live in different collections with overlapping ids, so the form
  // submits them as two separate arrays.
  const [unbilledPurchaseOrders, setUnbilledPurchaseOrders] = useState<UnbilledPurchaseOrderOption[]>([]);
  const [orderStatuses, setOrderStatuses] = useState<OrderStatus[]>([]);
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [modalState, setModalState] = useState<ModalState>(null);
  const [view, setView] = useState<View>("brief");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [orderNoSort, setOrderNoSort] = useState<OrderNoSort>(null);
  // Customer ids ticked in the dropdown beside the "Customer" header. Empty
  // means no filter — every order is shown.
  const [customerFilterIds, setCustomerFilterIds] = useState<number[]>([]);
  // The order whose status dropdown is mid-save, and the reason the last
  // attempt failed. Only one row can be saving at a time — the dropdown
  // disables itself while its own request is in flight.
  const [statusSavingId, setStatusSavingId] = useState<number | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  // A dropdown cancellation waiting on the admin's confirmation, and what the
  // last move into or out of "Cancelled" did to invoices, from either the
  // dropdown or the form.
  const [pendingCancel, setPendingCancel] = useState<{
    order: SalesOrder;
    statusId: number;
    impact: SalesOrderCancellationImpact;
  } | null>(null);
  const [invoiceChanges, setInvoiceChanges] = useState<InvoiceChanges>(NO_INVOICE_CHANGES);

  const customersById = new Map(customers.map((c) => [c.id, c]));
  const statusesById = new Map(orderStatuses.map((s) => [s.id, s]));
  const sortedStatuses = [...orderStatuses].sort((a, b) => a.id - b.id);
  // The same seeded list the filter pills are built from, in the shape the
  // row dropdowns take.
  const statusOptions = sortedStatuses.map((orderStatus) => ({
    value: orderStatus.id,
    label: orderStatus.statusName,
  }));
  const customerName = (order: SalesOrder) => customersById.get(order.custId)?.name;
  // Only customers who actually have an order, A-Z — a customer with nothing
  // to filter to would just be a checkbox that empties the table. Labelled
  // name plus department, like the order form's picker, since the same
  // registered name appears once per department.
  const customerFilterOptions = [...new Set(orders.map((order) => order.custId))]
    .map((custId) => {
      const customer = customersById.get(custId);
      return { value: custId, label: customer ? customerLabel(customer) : `Customer #${custId}` };
    })
    .sort((a, b) => a.label.localeCompare(b.label));
  const customerFilterSet = new Set(customerFilterIds);
  const visibleOrders = orders
    .filter((order) => statusFilter === "all" || order.orderStatusId === statusFilter)
    .filter((order) => customerFilterSet.size === 0 || customerFilterSet.has(order.custId))
    .sort(
      orderNoSort === null
        ? byNewestFirst
        : (a, b) => (orderNoSort === "asc" ? a.orderNo - b.orderNo : b.orderNo - a.orderNo),
    );

  const emptyMessage = `No ${
    statusFilter === "all" ? "" : `${statusesById.get(statusFilter)?.statusName.toLowerCase()} `
  }sales orders${customerFilterIds.length > 0 ? " for the selected customers" : ""}.`;

  function cycleOrderNoSort() {
    setOrderNoSort((current) => (current === null ? "asc" : current === "asc" ? "desc" : null));
  }

  useEffect(() => {
    let cancelled = false;

    Promise.all([
      fetchSalesOrders(),
      fetchCustomerList(),
      fetchProducts(),
      fetchPurchaseOrderList(),
      fetchUnbilledPurchaseOrderList(),
      fetchOrderStatusList(),
    ])
      .then(
        ([
          orderData,
          customerData,
          productData,
          purchaseOrderData,
          unbilledPurchaseOrderData,
          orderStatusData,
        ]) => {
          if (cancelled) return;
          setOrders(orderData);
          setCustomers(customerData);
          setProducts(productData);
          setPurchaseOrders(purchaseOrderData);
          setUnbilledPurchaseOrders(unbilledPurchaseOrderData);
          setOrderStatuses(orderStatusData);
          setLoadState("loaded");
        },
      )
      .catch(() => {
        // A failed fetch (e.g. the backend being unreachable) falls back to
        // an empty list rather than showing a scary error.
        if (cancelled) return;
        setLoadState("loaded");
      });

    return () => {
      cancelled = true;
    };
  }, []);

  // Re-fetches the full list instead of upserting a client-constructed
  // order, since create_new_sales_order/update_sales_order_details only
  // return {message} — no real id to key off of (same reasoning as
  // purchase-orders-tab.tsx's handleSaved).
  function handleSaved(changes: InvoiceChanges) {
    setModalState(null);
    setInvoiceChanges(changes);
    fetchSalesOrders()
      .then(setOrders)
      .catch(() => {
        // Keep showing the previous list rather than clearing it on a
        // transient refetch failure — the save itself already succeeded.
      });
  }

  // The Status column's dropdown. Applied optimistically — the cell (and,
  // under an active status filter, whether the row is listed at all) follows
  // the new status straight away — then rolled back if the backend refuses.
  // It can refuse: moving an order into "Delivered"/"Completed" takes its
  // quantities out of stock, and there may not be enough (see
  // update_sales_order_status in backend/app/api/routes/sales_orders.py).
  //
  // Unlike handleSaved this doesn't re-fetch: one field changed, and its new
  // value is exactly what was just sent.
  async function handleStatusChange(order: SalesOrder, nextStatusId: number) {
    if (nextStatusId === order.orderStatusId) return;

    // Cancelling voids the order's unpaid invoices, so the admin sees them
    // first if there are any. If the check itself fails the order stays as it
    // is, rather than voiding invoices the admin was never shown.
    if (statusesById.get(nextStatusId)?.statusName === CANCELLED_STATUS_NAME) {
      setStatusError(null);
      setStatusSavingId(order.id);
      try {
        const impact = await fetchSalesOrderCancellationImpact(order.id);
        if (cancellationAffectsInvoices(impact)) {
          setPendingCancel({ order, statusId: nextStatusId, impact });
          setStatusSavingId(null);
          return;
        }
      } catch {
        setStatusError("Couldn't check this order's invoices, so it wasn't cancelled. Please try again.");
        setStatusSavingId(null);
        return;
      }
    }

    await saveStatusChange(order, nextStatusId);
  }

  async function saveStatusChange(order: SalesOrder, nextStatusId: number) {
    const previousStatusId = order.orderStatusId;
    const applyStatus = (statusId: number) =>
      setOrders((current) =>
        current.map((row) => (row.id === order.id ? { ...row, orderStatusId: statusId } : row)),
      );

    setStatusError(null);
    setInvoiceChanges(NO_INVOICE_CHANGES);
    setStatusSavingId(order.id);
    applyStatus(nextStatusId);

    const { error, invoiceChanges: changes } = await updateSalesOrderStatus(order.id, nextStatusId);

    setStatusSavingId(null);
    setInvoiceChanges(changes);
    if (error) {
      applyStatus(previousStatusId);
      setStatusError(error);
    }
  }

  return (
    <>
      {/* Status pills and the "new order" button share one row. They used to be
          two stacked rows, with a third above them for a subtitle that only
          restated the page subtext in orders-page-client.tsx — three rows of
          chrome that left barely two orders visible under it. */}
      <div className={`${styles.filterToggleRow} ${styles.filterToggleRowCompact}`}>
        <div className={styles.viewToggle} role="tablist" aria-label="Sales order status">
          <button
            type="button"
            role="tab"
            aria-selected={statusFilter === "all"}
            onClick={() => setStatusFilter("all")}
            className={`${styles.viewToggleButton} ${statusFilter === "all" ? styles.viewToggleButtonActive : ""}`}
          >
            All
          </button>
          {sortedStatuses.map((orderStatus) => (
            <button
              key={orderStatus.id}
              type="button"
              role="tab"
              aria-selected={statusFilter === orderStatus.id}
              onClick={() => setStatusFilter(orderStatus.id)}
              className={`${styles.viewToggleButton} ${statusFilter === orderStatus.id ? styles.viewToggleButtonActive : ""}`}
            >
              {orderStatus.statusName}
            </button>
          ))}
        </div>

        <div className={styles.filterToggleRowEndGroup}>
          <div className={styles.viewToggle} role="tablist" aria-label="Sales orders view">
            {VIEWS.map(({ value, label }) => (
              <button
                key={value}
                type="button"
                role="tab"
                aria-selected={view === value}
                onClick={() => setView(value)}
                className={`${styles.viewToggleButton} ${view === value ? styles.viewToggleButtonActive : ""}`}
              >
                {label}
              </button>
            ))}
          </div>

          <Button type="button" variant="primary" onClick={() => setModalState({ mode: "add" })}>
            + New sales order
          </Button>
        </div>
      </div>

      {statusError && (
        <p role="alert" aria-live="polite" className={styles.formError}>
          {statusError}
        </p>
      )}

      {invoiceChanges.voidedInvoiceNos.length > 0 && (
        <p role="status" className={styles.poUpdatedNotice}>
          Order cancelled, along with {invoiceChanges.voidedInvoiceNos.length === 1 ? "invoice" : "invoices"}{" "}
          {invoiceChanges.voidedInvoiceNos.join(", ")}.
        </p>
      )}

      {invoiceChanges.restoredInvoiceNos.length > 0 && (
        <p role="status" className={styles.poUpdatedNotice}>
          Restored {invoiceChanges.restoredInvoiceNos.length === 1 ? "invoice" : "invoices"}{" "}
          {invoiceChanges.restoredInvoiceNos.join(", ")}.
        </p>
      )}

      {invoiceChanges.outOfSyncInvoiceNos.length > 0 && (
        <p role="status" className={styles.poUpdatedNotice}>
          Issued {invoiceChanges.outOfSyncInvoiceNos.length === 1 ? "invoice" : "invoices"}{" "}
          {invoiceChanges.outOfSyncInvoiceNos.join(", ")} no longer{" "}
          {invoiceChanges.outOfSyncInvoiceNos.length === 1 ? "matches" : "match"} this order. An Administrator can
          update {invoiceChanges.outOfSyncInvoiceNos.length === 1 ? "it" : "them"} from Invoices with “Update from
          sales order”.
        </p>
      )}

      {invoiceChanges.unrestoredInvoices.map((reason) => (
        <p key={reason} role="alert" className={styles.formError}>
          Couldn&apos;t restore {reason}
        </p>
      ))}

      {view === "detail" ? (
        <SalesOrderCostingTable
          statusFilter={statusFilter}
          customerFilterIds={customerFilterIds}
          onCustomerFilterChange={setCustomerFilterIds}
          customerFilterOptions={customerFilterOptions}
          customerName={(custId) => customersById.get(custId)?.name}
          orderNoSort={orderNoSort}
          onCycleOrderNoSort={cycleOrderNoSort}
          emptyMessage={emptyMessage}
        />
      ) : (
        <div className={styles.tableWrap}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th
                  className={styles.tableHeadCell}
                  aria-sort={
                    orderNoSort === "asc" ? "ascending" : orderNoSort === "desc" ? "descending" : "none"
                  }
                >
                  <span className={styles.tableHeadControls}>
                    Order no.
                    <button
                      type="button"
                      onClick={cycleOrderNoSort}
                      className={styles.tableHeadButton}
                      aria-label={
                        orderNoSort === null
                          ? "Sort by order number, ascending"
                          : orderNoSort === "asc"
                            ? "Sort by order number, descending"
                            : "Clear order number sort"
                      }
                      title="Sort by order number"
                    >
                      <ChevronUpIcon
                        className={`${styles.sortChevron} ${orderNoSort === "asc" ? styles.sortChevronActive : ""}`}
                      />
                      <ChevronDownIcon
                        className={`${styles.sortChevron} ${orderNoSort === "desc" ? styles.sortChevronActive : ""}`}
                      />
                    </button>
                  </span>
                </th>
                <th className={styles.tableHeadCell}>Details</th>
                <th className={styles.tableHeadCell}>Date</th>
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
                <th className={styles.tableHeadCell}>Status</th>
                <th className={styles.tableHeadCell}>Before tax</th>
                <th className={styles.tableHeadCell}>After tax</th>
                <th className={styles.tableHeadCell}>Description</th>
              </tr>
            </thead>
            <tbody>
              {visibleOrders.map((order, index) => (
                <tr
                  key={order.id || `${order.orderNo}-${index}`}
                  onDoubleClick={() => setModalState({ mode: "edit", order })}
                  className={styles.tableRow}
                >
                  <td className={`${styles.tableCell} ${styles.tableCellPrimary}`}>
                    {order.orderNo}
                    {order.poUpdatedFlag && <span className={styles.inactiveBadge}>PO updated</span>}
                  </td>
                  <td className={styles.tableCell}>
                    <Link
                      href={`/admin/orders/sales/${order.id}/details`}
                      onClick={(event) => event.stopPropagation()}
                      className={styles.tableActionButton}
                    >
                      Add details
                    </Link>
                  </td>
                  <td className={styles.tableCell}>{formatDate(order.date)}</td>
                  <td className={styles.tableCell}>{customerName(order) ?? "—"}</td>
                  <td className={statusCellClassName(statusesById.get(order.orderStatusId)?.statusName)}>
                    <StatusSelect
                      value={order.orderStatusId}
                      options={statusOptions}
                      label={`Status for order ${order.orderNo}`}
                      disabled={statusSavingId === order.id}
                      onChange={(nextStatusId) => void handleStatusChange(order, nextStatusId)}
                    />
                  </td>
                  <td className={styles.tableCell}>₹{order.totalAmountBeforeTax.toFixed(2)}</td>
                  <td className={styles.tableCell}>₹{order.totalAmountAfterTax.toFixed(2)}</td>
                  <td className={styles.tableCell}>{order.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {loadState === "loading" && <p className={styles.pageSubtext}>Loading sales orders…</p>}
          {loadState === "loaded" && visibleOrders.length === 0 && (
            <p className={styles.pageSubtext}>{emptyMessage}</p>
          )}
        </div>
      )}

      {modalState && (
        <SalesOrderFormModal
          mode={modalState.mode}
          initialOrder={modalState.mode === "edit" ? modalState.order : undefined}
          customers={customers}
          products={products}
          purchaseOrders={purchaseOrders}
          unbilledPurchaseOrders={unbilledPurchaseOrders}
          orderStatuses={orderStatuses}
          onClose={() => setModalState(null)}
          onSaved={handleSaved}
        />
      )}

      {pendingCancel && (
        <CancelSalesOrderConfirmModal
          orderNo={pendingCancel.order.orderNo}
          impact={pendingCancel.impact}
          onKeep={() => setPendingCancel(null)}
          onConfirm={() => {
            setPendingCancel(null);
            void saveStatusChange(pendingCancel.order, pendingCancel.statusId);
          }}
        />
      )}
    </>
  );
}
