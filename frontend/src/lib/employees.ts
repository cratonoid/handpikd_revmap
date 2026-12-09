// ---------------------------------------------------------------------------
// Accounts → Employees (backend/app/api/routes/employees.py)
// ---------------------------------------------------------------------------
// Administrator-only: who the company pays, each month's salary
// disbursement, and that month's payslip (preview as PDF, or email it).
// Amounts travel as numbers; the forms hold them as strings while typing
// (PayslipLine from lib/payslips.ts).
import { apiFetch } from "@/lib/api";
import type { PayslipLine } from "@/lib/payslips";

export type PayLine = { label: string; amount: number };

export type Employee = {
  id: number;
  name: string;
  mail: string;
  employeeCode: string;
  designation: string;
  department: string;
  dateOfJoining: string | null;
  pan: string;
  bankAccount: string;
  userId: number | null;
  earnings: PayLine[];
  deductions: PayLine[];
  netPay: number;
  isActive: boolean;
};

export type EmployeeInput = Omit<Employee, "id" | "netPay" | "isActive" | "earnings" | "deductions"> & {
  earnings: PayslipLine[];
  deductions: PayslipLine[];
};

export type Disbursement = {
  id: number;
  employeeId: number;
  employeeName: string;
  year: number;
  month: number;
  earnings: PayLine[];
  deductions: PayLine[];
  gross: number;
  totalDeductions: number;
  netPay: number;
  workingDays: number | null;
  paidDays: number | null;
  paidOn: string | null;
  paymentMode: string;
  reference: string;
  note: string;
  payslipSentAt: string | null;
  payslipSentTo: string;
};

export type DisbursementInput = {
  id: number | null;
  employeeId: number;
  year: number;
  month: number;
  earnings: PayslipLine[];
  deductions: PayslipLine[];
  workingDays: string;
  paidDays: string;
  paidOn: string;
  paymentMode: string;
  reference: string;
  note: string;
};

export type PayslipSignatory = { signatoryName: string; signatoryDesignation: string; includeSignature: boolean };

/* eslint-disable @typescript-eslint/no-explicit-any */
function toEmployee(item: any): Employee {
  return {
    id: item.id,
    name: item.name,
    mail: item.mail,
    employeeCode: item.employee_code,
    designation: item.designation,
    department: item.department,
    dateOfJoining: item.date_of_joining,
    pan: item.pan,
    bankAccount: item.bank_account,
    userId: item.user_id,
    earnings: item.earnings,
    deductions: item.deductions,
    netPay: item.net_pay,
    isActive: item.is_active,
  };
}

function toDisbursement(item: any): Disbursement {
  return {
    id: item.id,
    employeeId: item.employee_id,
    employeeName: item.employee_name,
    year: item.year,
    month: item.month,
    earnings: item.earnings,
    deductions: item.deductions,
    gross: item.gross,
    totalDeductions: item.total_deductions,
    netPay: item.net_pay,
    workingDays: item.working_days,
    paidDays: item.paid_days,
    paidOn: item.paid_on,
    paymentMode: item.payment_mode,
    reference: item.reference,
    note: item.note,
    payslipSentAt: item.payslip_sent_at,
    payslipSentTo: item.payslip_sent_to,
  };
}
/* eslint-enable @typescript-eslint/no-explicit-any */

async function errorDetail(response: Response, fallback: string): Promise<string> {
  const body = await response.json().catch(() => null);
  if (typeof body?.detail === "string") return body.detail;
  if (Array.isArray(body?.detail) && typeof body.detail[0]?.msg === "string") {
    return body.detail[0].msg.replace(/^Value error, /, "");
  }
  return fallback;
}

async function request(path: string, fallback: string, payload?: unknown): Promise<Response> {
  const response = await apiFetch(
    path,
    payload === undefined
      ? {}
      : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) },
  );
  if (!response.ok) throw new Error(await errorDetail(response, fallback));
  return response;
}

function linesBody(lines: PayslipLine[]) {
  return lines
    .filter((line) => line.label.trim() || line.amount.trim())
    .map((line) => ({ label: line.label.trim(), amount: line.amount.trim() || "0" }));
}

function blankToNull(value: string): string | null {
  return value.trim() === "" ? null : value.trim();
}

function employeeBody(input: EmployeeInput) {
  return {
    name: input.name,
    mail: input.mail,
    employee_code: input.employeeCode,
    designation: input.designation,
    department: input.department,
    date_of_joining: input.dateOfJoining || null,
    pan: input.pan,
    bank_account: input.bankAccount,
    user_id: input.userId,
    earnings: linesBody(input.earnings),
    deductions: linesBody(input.deductions),
  };
}

export async function fetchEmployees(): Promise<Employee[]> {
  const response = await request("/admin/employees/list", "Couldn't load employees");
  return (await response.json()).map(toEmployee);
}

export async function saveEmployee(id: number | null, input: EmployeeInput): Promise<Employee> {
  const body = employeeBody(input);
  const response =
    id === null
      ? await request("/admin/employees/add", "Couldn't add the employee.", body)
      : await request("/admin/employees/update", "Couldn't save the employee.", { id, ...body });
  return toEmployee(await response.json());
}

export async function setEmployeeActive(id: number, isActive: boolean): Promise<Employee> {
  const response = await request("/admin/employees/set_active", "Couldn't update the employee.", {
    id,
    is_active: isActive,
  });
  return toEmployee(await response.json());
}

export async function fetchDisbursements(year: number): Promise<Disbursement[]> {
  const response = await request(`/admin/employees/disbursements?year=${year}`, "Couldn't load salary records");
  return (await response.json()).map(toDisbursement);
}

export async function saveDisbursement(input: DisbursementInput): Promise<Disbursement> {
  const response = await request("/admin/employees/disbursements/save", "Couldn't save the salary record.", {
    id: input.id,
    employee_id: input.employeeId,
    year: input.year,
    month: input.month,
    earnings: linesBody(input.earnings),
    deductions: linesBody(input.deductions),
    working_days: blankToNull(input.workingDays),
    paid_days: blankToNull(input.paidDays),
    paid_on: input.paidOn || null,
    payment_mode: input.paymentMode,
    reference: input.reference,
    note: input.note,
  });
  return toDisbursement(await response.json());
}

export async function deleteDisbursement(id: number): Promise<void> {
  await request("/admin/employees/disbursements/delete", "Couldn't delete the salary record.", { id });
}

function signatoryBody(id: number, signatory: PayslipSignatory) {
  return {
    id,
    signatory_name: signatory.signatoryName,
    signatory_designation: signatory.signatoryDesignation,
    include_signature: signatory.includeSignature,
  };
}

export async function fetchDisbursementPayslip(id: number, signatory: PayslipSignatory): Promise<Blob> {
  const response = await request(
    "/admin/employees/disbursements/payslip",
    "Couldn't build the payslip.",
    signatoryBody(id, signatory),
  );
  return response.blob();
}

export async function sendDisbursementPayslip(id: number, signatory: PayslipSignatory): Promise<string> {
  const response = await request(
    "/admin/employees/disbursements/send_payslip",
    "Couldn't send the payslip.",
    signatoryBody(id, signatory),
  );
  return (await response.json()).message;
}
