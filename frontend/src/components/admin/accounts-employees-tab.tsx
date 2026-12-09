"use client";

// ---------------------------------------------------------------------------
// <AccountsEmployeesTab> — Accounts → Employees (Administrators only)
// ---------------------------------------------------------------------------
// Two lists:
//   - Employees: who the company pays, with their usual monthly pay lines.
//     Someone who has left is marked inactive, never deleted, so their past
//     payslips stay.
//   - Salary disbursements for a year: one row per employee per month, what
//     was paid, when and how. Each row's payslip can be previewed as a PDF
//     or emailed to the employee; the date it was last sent is shown.
// A new month starts from the employee's usual pay lines and can be changed
// for that month alone. The backend (routes/employees.py) checks the
// figures and that only an Administrator gets here at all.
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Button } from "@/components/button";
import { XMarkIcon } from "@/components/icons";
import { formatDateTime } from "@/lib/format-date";
import {
  deleteDisbursement,
  fetchDisbursementPayslip,
  fetchDisbursements,
  fetchEmployees,
  saveDisbursement,
  saveEmployee,
  sendDisbursementPayslip,
  setEmployeeActive,
  type Disbursement,
  type DisbursementInput,
  type Employee,
  type EmployeeInput,
  type PayLine,
  type PayslipSignatory,
} from "@/lib/employees";
import { DEFAULT_DEDUCTIONS, DEFAULT_EARNINGS, MONTH_NAMES, formatInr, sumLines, type PayslipLine } from "@/lib/payslips";
import { fetchPersonalDetails } from "@/lib/personal-details";
import styles from "@/styles/dashboard.module.css";

function errorText(caught: unknown, fallback: string): string {
  return caught instanceof Error ? caught.message : fallback;
}

function toFormLines(lines: PayLine[], fallback: PayslipLine[]): PayslipLine[] {
  return lines.length > 0 ? lines.map((line) => ({ label: line.label, amount: String(line.amount) })) : fallback;
}

function formatDay(value: string | null): string {
  if (!value) return "—";
  const [year, month, day] = value.split("-");
  return `${day}/${month}/${year}`;
}

export function AccountsEmployeesTab() {
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [records, setRecords] = useState<Disbursement[]>([]);
  const [year, setYear] = useState(() => new Date().getFullYear());
  const [showInactive, setShowInactive] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [editingEmployee, setEditingEmployee] = useState<Employee | "new" | null>(null);
  const [editingRecord, setEditingRecord] = useState<DisbursementInput | null>(null);
  const [signatory, setSignatory] = useState<PayslipSignatory>({
    signatoryName: "",
    signatoryDesignation: "Authorised Signatory",
    includeSignature: false,
  });

  const loadEmployees = useCallback(async () => {
    try {
      setEmployees(await fetchEmployees());
    } catch (caught) {
      setError(errorText(caught, "Couldn't load employees."));
    }
  }, []);

  const loadRecords = useCallback(async (forYear: number) => {
    try {
      setRecords(await fetchDisbursements(forYear));
    } catch (caught) {
      setError(errorText(caught, "Couldn't load salary records."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    queueMicrotask(() => void loadEmployees());
    fetchPersonalDetails()
      .then((details) =>
        setSignatory((current) => ({
          ...current,
          signatoryName: details.name ?? "",
          includeSignature: Boolean(details.signature_image),
        })),
      )
      .catch(() => {});
  }, [loadEmployees]);

  useEffect(() => {
    queueMicrotask(() => void loadRecords(year));
  }, [year, loadRecords]);

  const shownEmployees = showInactive ? employees : employees.filter((employee) => employee.isActive);
  const yearTotal = useMemo(() => records.reduce((total, record) => total + record.netPay, 0), [records]);

  function startRecord(employee: Employee) {
    const now = new Date();
    setNotice(null);
    setEditingRecord({
      id: null,
      employeeId: employee.id,
      year: now.getFullYear(),
      month: now.getMonth() + 1,
      earnings: toFormLines(employee.earnings, DEFAULT_EARNINGS),
      deductions: toFormLines(employee.deductions, DEFAULT_DEDUCTIONS),
      workingDays: "",
      paidDays: "",
      paidOn: "",
      paymentMode: "Bank transfer",
      reference: "",
      note: "",
    });
  }

  function editRecord(record: Disbursement) {
    setNotice(null);
    setEditingRecord({
      id: record.id,
      employeeId: record.employeeId,
      year: record.year,
      month: record.month,
      earnings: toFormLines(record.earnings, DEFAULT_EARNINGS),
      deductions: toFormLines(record.deductions, []),
      workingDays: record.workingDays === null ? "" : String(record.workingDays),
      paidDays: record.paidDays === null ? "" : String(record.paidDays),
      paidOn: record.paidOn ?? "",
      paymentMode: record.paymentMode,
      reference: record.reference,
      note: record.note,
    });
  }

  async function handleToggleActive(employee: Employee) {
    const verb = employee.isActive ? "Mark" : "Restore";
    if (!window.confirm(`${verb} ${employee.name} as ${employee.isActive ? "no longer working here" : "active"}?`)) return;
    setBusyId(employee.id);
    try {
      const saved = await setEmployeeActive(employee.id, !employee.isActive);
      setEmployees((previous) => previous.map((item) => (item.id === saved.id ? saved : item)));
    } catch (caught) {
      setError(errorText(caught, "Couldn't update the employee."));
    } finally {
      setBusyId(null);
    }
  }

  async function handlePreview(record: Disbursement) {
    setBusyId(record.id);
    setError(null);
    // Opened before the await so a popup blocker treats it as the click's own window.
    const preview = window.open("", "_blank");
    try {
      const blob = await fetchDisbursementPayslip(record.id, signatory);
      const url = URL.createObjectURL(blob);
      if (preview) preview.location.href = url;
      else window.location.assign(url);
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (caught) {
      preview?.close();
      setError(errorText(caught, "Couldn't build the payslip."));
    } finally {
      setBusyId(null);
    }
  }

  async function handleSend(record: Disbursement) {
    const employee = employees.find((item) => item.id === record.employeeId);
    if (!employee?.mail) {
      setError(`Add ${record.employeeName}'s email address first (Edit, under Employees).`);
      return;
    }
    const period = `${MONTH_NAMES[record.month - 1]} ${record.year}`;
    const again = record.payslipSentAt ? " again" : "";
    if (!window.confirm(`Email ${record.employeeName}'s payslip for ${period}${again} to ${employee.mail}?`)) return;
    setBusyId(record.id);
    setError(null);
    try {
      setNotice(await sendDisbursementPayslip(record.id, signatory));
      await loadRecords(year);
    } catch (caught) {
      setError(errorText(caught, "Couldn't send the payslip."));
    } finally {
      setBusyId(null);
    }
  }

  async function handleDelete(record: Disbursement) {
    const period = `${MONTH_NAMES[record.month - 1]} ${record.year}`;
    if (!window.confirm(`Delete ${record.employeeName}'s salary record for ${period}? This can't be undone.`)) return;
    setBusyId(record.id);
    setError(null);
    try {
      await deleteDisbursement(record.id);
      setRecords((previous) => previous.filter((item) => item.id !== record.id));
    } catch (caught) {
      setError(errorText(caught, "Couldn't delete the salary record."));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <>
      {error && (
        <p role="alert" className={styles.formError}>
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className={styles.formHint}>
          {notice}
        </p>
      )}

      <div className={styles.leaveCalendarHeader}>
        <h2 className={styles.leaveCalendarTitle}>Employees</h2>
        <div className={styles.pageHeaderActions}>
          <label className={styles.sectionChecklistItem}>
            <input
              type="checkbox"
              checked={showInactive}
              onChange={(event) => setShowInactive(event.target.checked)}
              className={styles.selectCheckbox}
            />
            <span>Show people who have left</span>
          </label>
          <Button type="button" variant="primary" onClick={() => setEditingEmployee("new")}>
            Add employee
          </Button>
        </div>
      </div>

      <div className={styles.tableWrap}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th className={styles.tableHeadCell}>Name</th>
              <th className={styles.tableHeadCell}>Designation</th>
              <th className={styles.tableHeadCell}>Email</th>
              <th className={styles.tableHeadCell}>Usual net pay</th>
              <th className={styles.tableHeadCell} aria-label="Actions" />
            </tr>
          </thead>
          <tbody>
            {shownEmployees.map((employee) => (
              <tr key={employee.id}>
                <td className={styles.tableCell}>
                  {employee.name}
                  {employee.employeeCode ? <span className={styles.formHint}> · {employee.employeeCode}</span> : null}
                  {!employee.isActive && <span className={styles.formHint}> (left)</span>}
                </td>
                <td className={styles.tableCell}>{employee.designation || "—"}</td>
                <td className={styles.tableCell}>{employee.mail || "—"}</td>
                <td className={styles.tableCell}>{employee.netPay ? `₹${formatInr(employee.netPay)}` : "—"}</td>
                <td className={styles.tableCell}>
                  <div className={styles.pageHeaderActions}>
                    {employee.isActive && (
                      <Button type="button" variant="primary" onClick={() => startRecord(employee)}>
                        Record salary
                      </Button>
                    )}
                    <Button type="button" variant="tertiary" onClick={() => setEditingEmployee(employee)}>
                      Edit
                    </Button>
                    <button
                      type="button"
                      onClick={() => void handleToggleActive(employee)}
                      disabled={busyId === employee.id}
                      className={`${styles.triggerButtonBase} ${employee.isActive ? styles.deleteTriggerButton : ""}`}
                    >
                      {employee.isActive ? "Mark as left" : "Restore"}
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {shownEmployees.length === 0 && (
          <p className={styles.pageSubtext}>No employees yet. Add one to start recording salaries.</p>
        )}
      </div>

      <div className={styles.leaveCalendarHeader} style={{ marginTop: "2rem" }}>
        <h2 className={styles.leaveCalendarTitle}>Salary disbursements</h2>
        <div className={styles.pageHeaderActions}>
          <Button type="button" variant="tertiary" onClick={() => setYear((value) => value - 1)}>
            ← {year - 1}
          </Button>
          <strong>{year}</strong>
          <Button type="button" variant="tertiary" onClick={() => setYear((value) => value + 1)}>
            {year + 1} →
          </Button>
        </div>
      </div>
      <p className={styles.pageSubtext}>
        {records.length > 0 ? `Total net pay recorded in ${year}: ₹${formatInr(yearTotal)}` : null}
      </p>

      <div className={styles.tableWrap}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th className={styles.tableHeadCell}>Month</th>
              <th className={styles.tableHeadCell}>Employee</th>
              <th className={styles.tableHeadCell}>Net pay</th>
              <th className={styles.tableHeadCell}>Paid on</th>
              <th className={styles.tableHeadCell}>Mode / reference</th>
              <th className={styles.tableHeadCell}>Payslip</th>
              <th className={styles.tableHeadCell} aria-label="Actions" />
            </tr>
          </thead>
          <tbody>
            {records.map((record) => (
              <tr key={record.id}>
                <td className={styles.tableCell}>{MONTH_NAMES[record.month - 1]}</td>
                <td className={styles.tableCell}>{record.employeeName}</td>
                <td className={styles.tableCell}>₹{formatInr(record.netPay)}</td>
                <td className={styles.tableCell}>
                  {record.paidOn ? formatDay(record.paidOn) : <span className={styles.statusProcessing}>Not paid yet</span>}
                </td>
                <td className={styles.tableCell}>
                  {[record.paymentMode, record.reference].filter(Boolean).join(" · ") || "—"}
                </td>
                <td className={styles.tableCell}>
                  {record.payslipSentAt ? `Sent ${formatDateTime(record.payslipSentAt)}` : "Not sent"}
                </td>
                <td className={styles.tableCell}>
                  <div className={styles.pageHeaderActions}>
                    <Button
                      type="button"
                      variant="tertiary"
                      onClick={() => void handlePreview(record)}
                      disabled={busyId === record.id}
                    >
                      Payslip
                    </Button>
                    <Button
                      type="button"
                      variant="primary"
                      onClick={() => void handleSend(record)}
                      disabled={busyId === record.id}
                    >
                      {record.payslipSentAt ? "Resend" : "Email payslip"}
                    </Button>
                    <Button type="button" variant="tertiary" onClick={() => editRecord(record)}>
                      Edit
                    </Button>
                    <button
                      type="button"
                      onClick={() => void handleDelete(record)}
                      disabled={busyId === record.id}
                      className={`${styles.triggerButtonBase} ${styles.deleteTriggerButton}`}
                    >
                      Delete
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {loading && <p className={styles.pageSubtext}>Loading…</p>}
        {!loading && records.length === 0 && (
          <p className={styles.pageSubtext}>No salaries recorded for {year}. Use Record salary next to an employee.</p>
        )}
      </div>

      {editingEmployee !== null && (
        <EmployeeFormModal
          employee={editingEmployee === "new" ? null : editingEmployee}
          onClose={() => setEditingEmployee(null)}
          onSaved={(saved) => {
            setEmployees((previous) =>
              previous.some((item) => item.id === saved.id)
                ? previous.map((item) => (item.id === saved.id ? saved : item))
                : [...previous, saved],
            );
            setEditingEmployee(null);
            void loadRecords(year);
          }}
        />
      )}

      {editingRecord !== null && (
        <DisbursementFormModal
          initial={editingRecord}
          employeeName={employees.find((item) => item.id === editingRecord.employeeId)?.name ?? ""}
          onClose={() => setEditingRecord(null)}
          onSaved={(saved) => {
            setEditingRecord(null);
            setNotice(
              `Saved ${saved.employeeName}'s salary for ${MONTH_NAMES[saved.month - 1]} ${saved.year}. Use Email payslip to send it.`,
            );
            if (saved.year !== year) setYear(saved.year);
            else void loadRecords(year);
          }}
        />
      )}
    </>
  );
}

// --- Shared pieces ------------------------------------------------------------------

function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  return (
    <div className={styles.modalBackdrop} onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={styles.modalPanel}
        onClick={(event) => event.stopPropagation()}
      >
        <div className={styles.modalHeader}>
          <h2 className={styles.modalTitle}>{title}</h2>
          <button type="button" onClick={onClose} aria-label="Close" className={styles.modalCloseButton}>
            <XMarkIcon className="h-5 w-5" />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

function Field({
  id,
  label,
  value,
  onChange,
  type = "text",
  required = false,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  type?: string;
  required?: boolean;
}) {
  return (
    <div>
      <label htmlFor={id} className={styles.formLabel}>
        {label}
        {required && <span className={styles.requiredMark}>*</span>}
      </label>
      <input
        id={id}
        type={type}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className={styles.formInput}
        step={type === "number" ? "any" : undefined}
      />
    </div>
  );
}

function PayLinesEditor({
  title,
  lines,
  onChange,
}: {
  title: string;
  lines: PayslipLine[];
  onChange: (lines: PayslipLine[]) => void;
}) {
  return (
    <div className={styles.formGridFullSpan}>
      <span className={styles.formLabel}>{title}</span>
      {lines.map((line, index) => (
        <div key={index} className={styles.leaveHolidayForm} style={{ margin: "0.25rem 0" }}>
          <input
            type="text"
            aria-label={`${title} name`}
            placeholder="Name"
            value={line.label}
            onChange={(event) =>
              onChange(lines.map((item, itemIndex) => (itemIndex === index ? { ...item, label: event.target.value } : item)))
            }
            className={styles.formInput}
          />
          <input
            type="number"
            min="0"
            step="any"
            aria-label={`${title} amount`}
            placeholder="Amount"
            value={line.amount}
            onChange={(event) =>
              onChange(lines.map((item, itemIndex) => (itemIndex === index ? { ...item, amount: event.target.value } : item)))
            }
            className={styles.formInput}
          />
          <button
            type="button"
            onClick={() => onChange(lines.filter((_, itemIndex) => itemIndex !== index))}
            className={`${styles.triggerButtonBase} ${styles.deleteTriggerButton}`}
            aria-label={`Remove ${line.label || "line"}`}
          >
            Remove
          </button>
        </div>
      ))}
      <button
        type="button"
        onClick={() => onChange([...lines, { label: "", amount: "" }])}
        className={styles.triggerButtonBase}
      >
        + Add line
      </button>
    </div>
  );
}

function PayTotals({ earnings, deductions }: { earnings: PayslipLine[]; deductions: PayslipLine[] }) {
  const gross = sumLines(earnings);
  const less = sumLines(deductions);
  return (
    <p className={`${styles.formGridFullSpan} ${styles.formHint}`}>
      Gross ₹{formatInr(gross)} − deductions ₹{formatInr(less)} = <strong>net ₹{formatInr(gross - less)}</strong>
    </p>
  );
}

// --- Employee form ------------------------------------------------------------------

function EmployeeFormModal({
  employee,
  onClose,
  onSaved,
}: {
  employee: Employee | null;
  onClose: () => void;
  onSaved: (employee: Employee) => void;
}) {
  const [form, setForm] = useState<EmployeeInput>(() => ({
    name: employee?.name ?? "",
    mail: employee?.mail ?? "",
    employeeCode: employee?.employeeCode ?? "",
    designation: employee?.designation ?? "",
    department: employee?.department ?? "",
    dateOfJoining: employee?.dateOfJoining ?? "",
    pan: employee?.pan ?? "",
    bankAccount: employee?.bankAccount ?? "",
    userId: employee?.userId ?? null,
    earnings: toFormLines(employee?.earnings ?? [], DEFAULT_EARNINGS),
    deductions: toFormLines(employee?.deductions ?? [], DEFAULT_DEDUCTIONS),
  }));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function update<K extends keyof EmployeeInput>(key: K, value: EmployeeInput[K]) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!form.name.trim()) return setError("Enter the employee's name.");
    setSaving(true);
    setError(null);
    try {
      onSaved(await saveEmployee(employee?.id ?? null, form));
    } catch (caught) {
      setError(errorText(caught, "Couldn't save the employee."));
      setSaving(false);
    }
  }

  return (
    <Modal title={employee ? `Edit ${employee.name}` : "Add employee"} onClose={onClose}>
      <form onSubmit={handleSubmit} noValidate className={styles.modalForm}>
        <div className={styles.formGrid}>
          <Field id="empName" label="Name" value={form.name} onChange={(v) => update("name", v)} required />
          <Field id="empMail" label="Email (payslips go here)" type="email" value={form.mail} onChange={(v) => update("mail", v)} />
          <Field id="empCode" label="Employee ID" value={form.employeeCode} onChange={(v) => update("employeeCode", v)} />
          <Field id="empDesignation" label="Designation" value={form.designation} onChange={(v) => update("designation", v)} />
          <Field id="empDepartment" label="Department" value={form.department} onChange={(v) => update("department", v)} />
          <Field
            id="empJoined"
            label="Date of joining"
            type="date"
            value={form.dateOfJoining ?? ""}
            onChange={(v) => update("dateOfJoining", v)}
          />
          <Field id="empPan" label="PAN" value={form.pan} onChange={(v) => update("pan", v)} />
          <Field id="empBank" label="Bank account" value={form.bankAccount} onChange={(v) => update("bankAccount", v)} />
          <p className={`${styles.formGridFullSpan} ${styles.formHint}`}>
            Usual monthly pay. Each month&apos;s salary starts from these and can be changed for that month alone.
          </p>
          <PayLinesEditor title="Earnings" lines={form.earnings} onChange={(lines) => update("earnings", lines)} />
          <PayLinesEditor title="Deductions" lines={form.deductions} onChange={(lines) => update("deductions", lines)} />
          <PayTotals earnings={form.earnings} deductions={form.deductions} />
        </div>
        {error && (
          <p role="alert" className={styles.formError}>
            {error}
          </p>
        )}
        <div className={styles.modalActions}>
          <div className={styles.modalActionsLeft} />
          <div className={styles.modalActionsRight}>
            <Button type="button" variant="tertiary" onClick={onClose} disabled={saving}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" disabled={saving}>
              {saving ? "Saving…" : employee ? "Save" : "Add employee"}
            </Button>
          </div>
        </div>
      </form>
    </Modal>
  );
}

// --- Salary record form -------------------------------------------------------------

function DisbursementFormModal({
  initial,
  employeeName,
  onClose,
  onSaved,
}: {
  initial: DisbursementInput;
  employeeName: string;
  onClose: () => void;
  onSaved: (record: Disbursement) => void;
}) {
  const [form, setForm] = useState<DisbursementInput>(initial);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function update<K extends keyof DisbursementInput>(key: K, value: DisbursementInput[K]) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (sumLines(form.earnings) <= 0) return setError("Enter at least one earning.");
    if (sumLines(form.deductions) > sumLines(form.earnings)) return setError("Deductions are more than the gross earnings.");
    setSaving(true);
    setError(null);
    try {
      onSaved(await saveDisbursement(form));
    } catch (caught) {
      setError(errorText(caught, "Couldn't save the salary record."));
      setSaving(false);
    }
  }

  const thisYear = new Date().getFullYear();
  const years = [thisYear - 2, thisYear - 1, thisYear, thisYear + 1];
  if (!years.includes(form.year)) years.unshift(form.year);

  return (
    <Modal title={`${initial.id ? "Edit" : "Record"} salary · ${employeeName}`} onClose={onClose}>
      <form onSubmit={handleSubmit} noValidate className={styles.modalForm}>
        <div className={styles.formGrid}>
          <div>
            <label htmlFor="payMonth" className={styles.formLabel}>
              Month<span className={styles.requiredMark}>*</span>
            </label>
            <select
              id="payMonth"
              value={form.month}
              onChange={(event) => update("month", Number(event.target.value))}
              className={styles.formInput}
            >
              {MONTH_NAMES.map((name, index) => (
                <option key={name} value={index + 1}>
                  {name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="payYear" className={styles.formLabel}>
              Year<span className={styles.requiredMark}>*</span>
            </label>
            <select
              id="payYear"
              value={form.year}
              onChange={(event) => update("year", Number(event.target.value))}
              className={styles.formInput}
            >
              {years.map((value) => (
                <option key={value} value={value}>
                  {value}
                </option>
              ))}
            </select>
          </div>
          <Field id="payWorking" label="Working days" type="number" value={form.workingDays} onChange={(v) => update("workingDays", v)} />
          <Field id="payPaidDays" label="Paid days" type="number" value={form.paidDays} onChange={(v) => update("paidDays", v)} />
          <PayLinesEditor title="Earnings" lines={form.earnings} onChange={(lines) => update("earnings", lines)} />
          <PayLinesEditor title="Deductions" lines={form.deductions} onChange={(lines) => update("deductions", lines)} />
          <PayTotals earnings={form.earnings} deductions={form.deductions} />
          <Field id="payPaidOn" label="Paid on (blank if not paid yet)" type="date" value={form.paidOn} onChange={(v) => update("paidOn", v)} />
          <Field id="payMode" label="Payment mode" value={form.paymentMode} onChange={(v) => update("paymentMode", v)} />
          <Field id="payRef" label="Bank / UPI reference" value={form.reference} onChange={(v) => update("reference", v)} />
          <div className={styles.formGridFullSpan}>
            <label htmlFor="payNote" className={styles.formLabel}>
              Note (printed on the payslip)
            </label>
            <textarea
              id="payNote"
              rows={2}
              maxLength={1000}
              value={form.note}
              onChange={(event) => update("note", event.target.value)}
              className={styles.formTextarea}
            />
          </div>
        </div>
        {error && (
          <p role="alert" className={styles.formError}>
            {error}
          </p>
        )}
        <div className={styles.modalActions}>
          <div className={styles.modalActionsLeft} />
          <div className={styles.modalActionsRight}>
            <Button type="button" variant="tertiary" onClick={onClose} disabled={saving}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" disabled={saving}>
              {saving ? "Saving…" : "Save"}
            </Button>
          </div>
        </div>
      </form>
    </Modal>
  );
}
