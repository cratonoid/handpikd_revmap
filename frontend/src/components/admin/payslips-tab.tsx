"use client";

// ---------------------------------------------------------------------------
// <PayslipsTab> — the Administrator-only "Payslips" tab of /admin/emails
// ---------------------------------------------------------------------------
// Fill in one employee's month, preview the PDF (printed on the same
// letterhead as Letters), then download it or email it to the employee as an
// attachment. Only shown to the built-in Administrator role, and the
// backend refuses everyone else (require_administrator in
// routes/payslips.py), so salaries stay with the people who already see
// everything.
//
// Nothing is saved: the email in Titan's Sent folder is the record. The
// form stays filled after sending, so the next employee's payslip only
// needs the fields that differ.
import { useEffect, useState } from "react";
import { Button } from "@/components/button";
import { fetchPersonalDetails } from "@/lib/personal-details";
import {
  DEFAULT_DEDUCTIONS,
  DEFAULT_EARNINGS,
  defaultMessage,
  fetchPayslipPdf,
  formatInr,
  MONTH_NAMES,
  payslipFileName,
  periodLabel,
  sendPayslip,
  sumLines,
  type PayslipForm,
  type PayslipLine,
} from "@/lib/payslips";
import dashboardStyles from "@/styles/dashboard.module.css";
import styles from "@/styles/emails.module.css";

type Busy = "preview" | "download" | "send" | null;

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

// Payslips usually go out for the month just ended, so default to the
// previous month until the last few days of the current one.
function defaultPeriod(): { year: number; month: number } {
  const today = new Date();
  const lastDay = new Date(today.getFullYear(), today.getMonth() + 1, 0).getDate();
  if (lastDay - today.getDate() <= 3) return { year: today.getFullYear(), month: today.getMonth() + 1 };
  const previous = new Date(today.getFullYear(), today.getMonth() - 1, 1);
  return { year: previous.getFullYear(), month: previous.getMonth() + 1 };
}

function emptyForm(): PayslipForm {
  return {
    ...defaultPeriod(),
    employeeName: "",
    employeeEmail: "",
    employeeId: "",
    designation: "",
    department: "",
    dateOfJoining: "",
    pan: "",
    bankAccount: "",
    workingDays: "",
    paidDays: "",
    payDate: "",
    paymentMode: "Bank transfer",
    earnings: DEFAULT_EARNINGS.map((line) => ({ ...line })),
    deductions: DEFAULT_DEDUCTIONS.map((line) => ({ ...line })),
    note: "",
    signatoryName: "",
    signatoryDesignation: "Authorised Signatory",
    includeSignature: false,
  };
}

export function PayslipsTab() {
  const [form, setForm] = useState<PayslipForm>(emptyForm);
  const [hasSignatureOnFile, setHasSignatureOnFile] = useState(false);
  const [message, setMessage] = useState("");
  const [messageEdited, setMessageEdited] = useState(false);
  const [includeEmailSignature, setIncludeEmailSignature] = useState(true);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewStale, setPreviewStale] = useState(false);
  const [busy, setBusy] = useState<Busy>(null);
  const [confirmingSend, setConfirmingSend] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);

  const period = periodLabel(form);
  // The email text follows the name and month until the admin edits it.
  const shownMessage = messageEdited ? message : defaultMessage(form.employeeName, period);

  useEffect(() => {
    fetchPersonalDetails()
      .then((details) => {
        setHasSignatureOnFile(Boolean(details.signature_image));
        setForm((current) => (current.signatoryName ? current : { ...current, signatoryName: details.name ?? "" }));
      })
      .catch(() => {});
  }, []);

  // Object URLs hold the PDF in memory until revoked.
  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  function update<K extends keyof PayslipForm>(key: K, value: PayslipForm[K]) {
    setForm((current) => ({ ...current, [key]: value }));
    setPreviewStale(true);
    setConfirmingSend(false);
    setResult(null);
  }

  function updateLine(kind: "earnings" | "deductions", index: number, patch: Partial<PayslipLine>) {
    update(
      kind,
      form[kind].map((line, lineIndex) => (lineIndex === index ? { ...line, ...patch } : line)),
    );
  }

  function addLine(kind: "earnings" | "deductions") {
    update(kind, [...form[kind], { label: "", amount: "" }]);
  }

  function removeLine(kind: "earnings" | "deductions", index: number) {
    update(
      kind,
      form[kind].filter((_, lineIndex) => lineIndex !== index),
    );
  }

  const gross = sumLines(form.earnings);
  const deductions = sumLines(form.deductions);
  const net = gross - deductions;

  function problem(forSending: boolean): string | null {
    if (!form.employeeName.trim()) return "Enter the employee's name.";
    if (gross <= 0) return "Enter at least one earning.";
    if (net < 0) return "Deductions are more than the gross earnings.";
    if (forSending && !EMAIL_RE.test(form.employeeEmail.trim())) return "Enter the employee's email address to send it.";
    return null;
  }

  async function handlePreview() {
    const issue = problem(false);
    if (issue) {
      setResult({ ok: false, text: issue });
      return;
    }
    setBusy("preview");
    setResult(null);
    try {
      const blob = await fetchPayslipPdf(form);
      setPreviewUrl(URL.createObjectURL(blob));
      setPreviewStale(false);
    } catch (caught) {
      setResult({ ok: false, text: caught instanceof Error ? caught.message : "Couldn't make the payslip PDF." });
    } finally {
      setBusy(null);
    }
  }

  async function handleDownload() {
    const issue = problem(false);
    if (issue) {
      setResult({ ok: false, text: issue });
      return;
    }
    setBusy("download");
    setResult(null);
    try {
      const url = URL.createObjectURL(await fetchPayslipPdf(form));
      const link = document.createElement("a");
      link.href = url;
      link.download = payslipFileName(form);
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (caught) {
      setResult({ ok: false, text: caught instanceof Error ? caught.message : "Couldn't make the payslip PDF." });
    } finally {
      setBusy(null);
    }
  }

  function handleSendClick() {
    const issue = problem(true);
    if (issue) {
      setResult({ ok: false, text: issue });
      return;
    }
    setResult(null);
    setConfirmingSend(true);
  }

  async function handleSend() {
    setBusy("send");
    setResult(null);
    try {
      const sent = await sendPayslip(form, shownMessage, includeEmailSignature);
      setResult({
        ok: true,
        text: sent.savedToSent ? sent.message : `${sent.message} (It couldn't be copied to the Titan Sent folder.)`,
      });
      setConfirmingSend(false);
    } catch (caught) {
      setResult({ ok: false, text: caught instanceof Error ? caught.message : "Couldn't send the payslip." });
    } finally {
      setBusy(null);
    }
  }

  const years = [form.year - 1, form.year, form.year + 1];

  return (
    <div className={styles.payslipLayout}>
      <div className={styles.payslipForm}>
        <p className={dashboardStyles.formHint}>
          Only Administrators can see this tab. Payslips aren&apos;t saved in the app; the email in your Titan Sent folder is
          the record. The form stays filled after sending, so for the next employee change only what differs.
        </p>

        <section className={styles.payslipSection}>
          <h2 className={styles.payslipSectionHeading}>Pay period</h2>
          <div className={dashboardStyles.formGrid}>
            <div>
              <label htmlFor="payslipMonth" className={dashboardStyles.formLabel}>
                Month
              </label>
              <select
                id="payslipMonth"
                value={form.month}
                onChange={(e) => update("month", Number(e.target.value))}
                className={dashboardStyles.formInput}
              >
                {MONTH_NAMES.map((name, index) => (
                  <option key={name} value={index + 1}>
                    {name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="payslipYear" className={dashboardStyles.formLabel}>
                Year
              </label>
              <select
                id="payslipYear"
                value={form.year}
                onChange={(e) => update("year", Number(e.target.value))}
                className={dashboardStyles.formInput}
              >
                {years.map((year) => (
                  <option key={year} value={year}>
                    {year}
                  </option>
                ))}
              </select>
            </div>
            <TextField id="payslipWorkingDays" label="Working days" value={form.workingDays} onChange={(v) => update("workingDays", v)} type="number" />
            <TextField id="payslipPaidDays" label="Paid days" value={form.paidDays} onChange={(v) => update("paidDays", v)} type="number" />
            <TextField id="payslipPayDate" label="Payment date" value={form.payDate} onChange={(v) => update("payDate", v)} type="date" />
            <TextField id="payslipPaymentMode" label="Payment mode" value={form.paymentMode} onChange={(v) => update("paymentMode", v)} placeholder="Bank transfer, UPI, cheque…" />
          </div>
        </section>

        <section className={styles.payslipSection}>
          <h2 className={styles.payslipSectionHeading}>Employee</h2>
          <div className={dashboardStyles.formGrid}>
            <TextField id="payslipName" label="Name" required value={form.employeeName} onChange={(v) => update("employeeName", v)} />
            <TextField id="payslipEmail" label="Email (to send it)" value={form.employeeEmail} onChange={(v) => update("employeeEmail", v)} type="email" />
            <TextField id="payslipDesignation" label="Designation" value={form.designation} onChange={(v) => update("designation", v)} />
            <TextField id="payslipDepartment" label="Department" value={form.department} onChange={(v) => update("department", v)} />
            <TextField id="payslipEmployeeId" label="Employee ID" value={form.employeeId} onChange={(v) => update("employeeId", v)} />
            <TextField id="payslipJoining" label="Date of joining" value={form.dateOfJoining} onChange={(v) => update("dateOfJoining", v)} type="date" />
            <TextField id="payslipPan" label="PAN" value={form.pan} onChange={(v) => update("pan", v.toUpperCase())} />
            <TextField id="payslipBank" label="Bank account" value={form.bankAccount} onChange={(v) => update("bankAccount", v)} placeholder="e.g. XXXX XXXX 4821" />
          </div>
          <p className={dashboardStyles.formHint}>Fields left empty are left off the payslip.</p>
        </section>

        <section className={styles.payslipSection}>
          <h2 className={styles.payslipSectionHeading}>Earnings &amp; deductions (INR)</h2>
          <div className={styles.payslipLinesGrid}>
            <LinesEditor
              title="Earnings"
              lines={form.earnings}
              total={gross}
              totalLabel="Gross earnings"
              onChange={(index, patch) => updateLine("earnings", index, patch)}
              onAdd={() => addLine("earnings")}
              onRemove={(index) => removeLine("earnings", index)}
            />
            <LinesEditor
              title="Deductions"
              lines={form.deductions}
              total={deductions}
              totalLabel="Total deductions"
              onChange={(index, patch) => updateLine("deductions", index, patch)}
              onAdd={() => addLine("deductions")}
              onRemove={(index) => removeLine("deductions", index)}
            />
          </div>
          <div className={styles.payslipNet}>
            <span>Net salary payable</span>
            <strong className={net < 0 ? styles.failedText : undefined}>INR {formatInr(net)}</strong>
          </div>
          <p className={dashboardStyles.formHint}>Rows left blank are skipped; a named row at 0 prints as 0.00.</p>
        </section>

        <section className={styles.payslipSection}>
          <h2 className={styles.payslipSectionHeading}>Note &amp; signature</h2>
          <div className={dashboardStyles.formGrid}>
            <div className={dashboardStyles.formGridFullSpan}>
              <label htmlFor="payslipNote" className={dashboardStyles.formLabel}>
                Note (optional)
              </label>
              <textarea
                id="payslipNote"
                rows={2}
                value={form.note}
                onChange={(e) => update("note", e.target.value)}
                placeholder="e.g. Incentives for this month are paid with next month's salary."
                className={dashboardStyles.formTextarea}
              />
            </div>
            <TextField id="payslipSignatory" label="Signed by" value={form.signatoryName} onChange={(v) => update("signatoryName", v)} />
            <TextField
              id="payslipSignatoryDesignation"
              label="Signatory designation"
              value={form.signatoryDesignation}
              onChange={(v) => update("signatoryDesignation", v)}
            />
            <div className={dashboardStyles.formGridFullSpan}>
              <label htmlFor="payslipIncludeSignature" className={dashboardStyles.formCheckboxField}>
                <input
                  id="payslipIncludeSignature"
                  type="checkbox"
                  checked={form.includeSignature}
                  onChange={(e) => update("includeSignature", e.target.checked)}
                  className={dashboardStyles.selectCheckbox}
                />
                <span className={dashboardStyles.formCheckboxText}>
                  <span className={dashboardStyles.formCheckboxLabel}>Include signature</span>
                  <span className={dashboardStyles.formCheckboxHint}>
                    {hasSignatureOnFile
                      ? "Prints the scanned signature from Company details, as on letters."
                      : "No signature uploaded yet. Add one under Company details, or leave this off."}
                  </span>
                </span>
              </label>
            </div>
          </div>
        </section>

        <section className={styles.payslipSection}>
          <h2 className={styles.payslipSectionHeading}>Email</h2>
          <p className={dashboardStyles.formHint}>
            Subject: <strong>Payslip for {period}</strong>. The PDF is attached.
          </p>
          <label htmlFor="payslipMessage" className={dashboardStyles.formLabel}>
            Message
          </label>
          <textarea
            id="payslipMessage"
            rows={6}
            value={shownMessage}
            onChange={(e) => {
              setMessage(e.target.value);
              setMessageEdited(true);
              setConfirmingSend(false);
            }}
            className={dashboardStyles.formTextarea}
          />
          {messageEdited && (
            <button
              type="button"
              onClick={() => setMessageEdited(false)}
              className={`${styles.smallButton} ${styles.payslipResetMessage}`}
            >
              Use the standard message
            </button>
          )}
          <label htmlFor="payslipEmailSignature" className={`${dashboardStyles.formCheckboxField} ${styles.payslipCheckboxSpaced}`}>
            <input
              id="payslipEmailSignature"
              type="checkbox"
              checked={includeEmailSignature}
              onChange={(e) => setIncludeEmailSignature(e.target.checked)}
              className={dashboardStyles.selectCheckbox}
            />
            <span className={dashboardStyles.formCheckboxText}>
              <span className={dashboardStyles.formCheckboxLabel}>Add my email signature</span>
            </span>
          </label>
        </section>

        {result && (
          <p role="status" className={result.ok ? styles.testOk : styles.testFailed}>
            {result.text}
          </p>
        )}

        <div className={styles.payslipActions}>
          {confirmingSend ? (
            <>
              <span className={dashboardStyles.deleteConfirmText}>
                Send the {period} payslip to <strong>{form.employeeEmail.trim()}</strong>?
              </span>
              <Button type="button" variant="tertiary" onClick={() => setConfirmingSend(false)} disabled={busy === "send"}>
                Cancel
              </Button>
              <Button type="button" variant="primary" onClick={() => void handleSend()} disabled={busy === "send"}>
                {busy === "send" ? "Sending…" : "Yes, send"}
              </Button>
            </>
          ) : (
            <>
              <button type="button" onClick={() => void handleDownload()} disabled={busy !== null} className={styles.smallButton}>
                {busy === "download" ? "Preparing…" : "Download PDF"}
              </button>
              <Button type="button" variant="secondary" onClick={() => void handlePreview()} disabled={busy !== null}>
                {busy === "preview" ? "Generating…" : previewUrl ? "Refresh preview" : "Preview"}
              </Button>
              <Button type="button" variant="primary" onClick={handleSendClick} disabled={busy !== null}>
                Send to employee
              </Button>
            </>
          )}
        </div>
      </div>

      <div className={styles.payslipPreview}>
        {previewUrl ? (
          <>
            {previewStale && <p className={styles.payslipStale}>The form has changed. Press Refresh preview to update this.</p>}
            <iframe src={previewUrl} title="Payslip preview" className={styles.payslipPreviewFrame} />
          </>
        ) : (
          <div className={styles.payslipPreviewEmpty}>
            <p>Press <strong>Preview</strong> to see the payslip PDF here before sending it.</p>
          </div>
        )}
      </div>
    </div>
  );
}

function TextField({
  id,
  label,
  value,
  onChange,
  type = "text",
  required = false,
  placeholder,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  type?: "text" | "email" | "date" | "number";
  required?: boolean;
  placeholder?: string;
}) {
  return (
    <div>
      <label htmlFor={id} className={dashboardStyles.formLabel}>
        {label}
        {required && <span className={dashboardStyles.requiredMark}>*</span>}
      </label>
      <input
        id={id}
        type={type}
        value={value}
        min={type === "number" ? 0 : undefined}
        step={type === "number" ? "0.5" : undefined}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        className={dashboardStyles.formInput}
      />
    </div>
  );
}

function LinesEditor({
  title,
  lines,
  total,
  totalLabel,
  onChange,
  onAdd,
  onRemove,
}: {
  title: string;
  lines: PayslipLine[];
  total: number;
  totalLabel: string;
  onChange: (index: number, patch: Partial<PayslipLine>) => void;
  onAdd: () => void;
  onRemove: (index: number) => void;
}) {
  return (
    <div className={styles.payslipLines}>
      <p className={dashboardStyles.formLabel}>{title}</p>
      {lines.map((line, index) => (
        <div key={index} className={styles.payslipLineRow}>
          <input
            type="text"
            aria-label={`${title} name ${index + 1}`}
            value={line.label}
            placeholder="Name"
            onChange={(e) => onChange(index, { label: e.target.value })}
            className={dashboardStyles.formInput}
          />
          <input
            type="number"
            min={0}
            step="0.01"
            inputMode="decimal"
            aria-label={`${title} amount ${index + 1}`}
            value={line.amount}
            placeholder="0.00"
            onChange={(e) => onChange(index, { amount: e.target.value })}
            className={`${dashboardStyles.formInput} ${styles.payslipAmountInput}`}
          />
          <button
            type="button"
            onClick={() => onRemove(index)}
            aria-label={`Remove ${line.label || `${title.toLowerCase()} row ${index + 1}`}`}
            className={styles.payslipRemoveLine}
          >
            ×
          </button>
        </div>
      ))}
      <div className={styles.payslipLinesFooter}>
        <button type="button" onClick={onAdd} className={styles.smallButton}>
          + Add row
        </button>
        <span>
          {totalLabel}: <strong>{formatInr(total)}</strong>
        </span>
      </div>
    </div>
  );
}
