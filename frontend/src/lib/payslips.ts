// ---------------------------------------------------------------------------
// Payslips: the Administrator-only tab of /admin/emails
// ---------------------------------------------------------------------------
// Backed by POST /admin/payslips/preview and /admin/payslips/send
// (backend/app/api/routes/payslips.py). Nothing is saved on the server: the
// form is the input, and the email filed in Titan's Sent folder is the record.
import { apiFetch } from "@/lib/api";

export type PayslipLine = { label: string; amount: string };

export type PayslipForm = {
  year: number;
  month: number; // 1-12
  employeeName: string;
  employeeEmail: string;
  employeeId: string;
  designation: string;
  department: string;
  dateOfJoining: string; // yyyy-mm-dd or ""
  pan: string;
  bankAccount: string;
  workingDays: string;
  paidDays: string;
  payDate: string; // yyyy-mm-dd or ""
  paymentMode: string;
  earnings: PayslipLine[];
  deductions: PayslipLine[];
  note: string;
  signatoryName: string;
  signatoryDesignation: string;
  includeSignature: boolean;
};

export const DEFAULT_EARNINGS: PayslipLine[] = [
  { label: "Basic Salary", amount: "" },
  { label: "House Rent Allowance", amount: "" },
  { label: "Other Allowances", amount: "" },
];

export const DEFAULT_DEDUCTIONS: PayslipLine[] = [
  { label: "Professional Tax", amount: "" },
  { label: "TDS", amount: "" },
];

export const MONTH_NAMES = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];

export function periodLabel(form: Pick<PayslipForm, "year" | "month">): string {
  return `${MONTH_NAMES[form.month - 1]} ${form.year}`;
}

// Same default the backend uses when the message is left blank
// (default_message in routes/payslips.py), shown so it can be edited.
export function defaultMessage(employeeName: string, period: string): string {
  const firstName = employeeName.trim().split(/\s+/)[0] || "there";
  return `Dear ${firstName},\n\nPlease find attached your payslip for ${period}.\n\nIf anything in it doesn't look right, just reply to this email.`;
}

export function lineAmount(line: PayslipLine): number {
  const value = Number(line.amount);
  return Number.isFinite(value) ? value : 0;
}

export function sumLines(lines: PayslipLine[]): number {
  return lines.reduce((total, line) => total + lineAmount(line), 0);
}

// 12,34,567.89: same grouping as format_inr in services/payslip_pdf.py.
export function formatInr(amount: number): string {
  return amount.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function blankToNull(value: string): string | null {
  return value.trim() === "" ? null : value.trim();
}

function toRequestBody(form: PayslipForm) {
  const lines = (rows: PayslipLine[]) =>
    rows.map((row) => ({ label: row.label, amount: row.amount.trim() === "" ? "0" : row.amount.trim() }));
  return {
    year: form.year,
    month: form.month,
    employee_name: form.employeeName,
    employee_email: form.employeeEmail,
    employee_id: form.employeeId,
    designation: form.designation,
    department: form.department,
    date_of_joining: blankToNull(form.dateOfJoining),
    pan: form.pan,
    bank_account: form.bankAccount,
    working_days: blankToNull(form.workingDays),
    paid_days: blankToNull(form.paidDays),
    pay_date: blankToNull(form.payDate),
    payment_mode: form.paymentMode,
    earnings: lines(form.earnings),
    deductions: lines(form.deductions),
    note: form.note,
    signatory_name: form.signatoryName,
    signatory_designation: form.signatoryDesignation,
    include_signature: form.includeSignature,
  };
}

// FastAPI answers a 400 with {detail: "..."} and a failed field check (422)
// with {detail: [{loc, msg}, ...]}; both are turned into one readable line.
async function errorMessage(response: Response, fallback: string): Promise<string> {
  const body: { detail?: unknown } = await response.json().catch(() => ({}));
  if (typeof body.detail === "string") {
    return body.detail.charAt(0).toUpperCase() + body.detail.slice(1);
  }
  if (Array.isArray(body.detail) && body.detail.length > 0) {
    const first = body.detail[0] as { loc?: unknown[]; msg?: string };
    const field = String(first.loc?.[first.loc.length - 1] ?? "").replace(/_/g, " ");
    const message = (first.msg ?? "").replace(/^Value error, /, "");
    return field ? `${field.charAt(0).toUpperCase() + field.slice(1)}: ${message}` : message || fallback;
  }
  return fallback;
}

export async function fetchPayslipPdf(form: PayslipForm): Promise<Blob> {
  const response = await apiFetch("/admin/payslips/preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(toRequestBody(form)),
  });
  if (!response.ok) {
    throw new Error(await errorMessage(response, "Couldn't make the payslip PDF."));
  }
  return response.blob();
}

export async function sendPayslip(
  form: PayslipForm,
  message: string,
  includeEmailSignature: boolean,
): Promise<{ message: string; savedToSent: boolean }> {
  const response = await apiFetch("/admin/payslips/send", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...toRequestBody(form), message, include_email_signature: includeEmailSignature }),
  });
  if (!response.ok) {
    throw new Error(await errorMessage(response, "Couldn't send the payslip."));
  }
  const body: { message: string; saved_to_sent: boolean } = await response.json();
  return { message: body.message, savedToSent: body.saved_to_sent };
}

export function payslipFileName(form: PayslipForm): string {
  const slug = form.employeeName.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "employee";
  return `payslip-${slug}-${form.year}-${String(form.month).padStart(2, "0")}.pdf`;
}
