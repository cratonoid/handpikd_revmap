// ---------------------------------------------------------------------------
// Leave management — /admin/leave (backend/app/api/routes/leave.py)
// ---------------------------------------------------------------------------
// Every team account applies for its own leave and sees the team calendar;
// approving needs the "leave" section (or the Administrator role). Dates are
// plain "YYYY-MM-DD" strings both ways, end date inclusive.
import { apiFetch } from "@/lib/api";

// earned/unpaid/other can no longer be applied for; past requests keep them.
export type LeaveType = "casual" | "sick" | "work_from_home" | "earned" | "unpaid" | "other";
export type LeaveStatus = "pending" | "approved" | "rejected" | "cancelled";

export const LEAVE_TYPE_OPTIONS: { value: LeaveType; label: string }[] = [
  { value: "casual", label: "Casual" },
  { value: "sick", label: "Sick" },
  { value: "work_from_home", label: "Work from home" },
];

export const LEAVE_TYPE_LABEL: Record<LeaveType, string> = {
  casual: "Casual",
  sick: "Sick",
  work_from_home: "Work from home",
  earned: "Earned",
  unpaid: "Unpaid",
  other: "Other",
};

export const LEAVE_STATUS_LABEL: Record<LeaveStatus, string> = {
  pending: "Pending",
  approved: "Approved",
  rejected: "Rejected",
  cancelled: "Cancelled",
};

export type Leave = {
  id: number;
  userId: number;
  userName: string;
  leaveType: LeaveType;
  startDate: string;
  endDate: string;
  halfDay: boolean;
  days: number;
  reason: string;
  status: LeaveStatus;
  createdAt: string;
  decidedBy: string;
  decidedAt: string | null;
  decisionNote: string;
};

export type CalendarLeave = {
  id: number;
  userId: number;
  userName: string;
  startDate: string;
  endDate: string;
  halfDay: boolean;
  status: LeaveStatus;
  workFromHome: boolean;
  // Only sent to approvers.
  leaveType: LeaveType | null;
};

export type LeaveAccess = { canApprove: boolean; canApply: boolean; canManageHolidays: boolean };

export type Holiday = { id: number; date: string; name: string };

export type TodayPerson = { userId: number; userName: string; halfDay: boolean; workFromHome: boolean };

export type LeaveToday = {
  date: string;
  isSunday: boolean;
  holiday: string | null;
  people: TodayPerson[];
  me: TodayPerson | null;
};

type TodayPersonResponse = { user_id: number; user_name: string; half_day: boolean; work_from_home: boolean };

type LeaveItemResponse = {
  id: number;
  user_id: number;
  user_name: string;
  leave_type: LeaveType;
  start_date: string;
  end_date: string;
  half_day: boolean;
  days: number;
  reason: string;
  status: LeaveStatus;
  created_at: string;
  decided_by: string;
  decided_at: string | null;
  decision_note: string;
};

type CalendarLeaveResponse = {
  id: number;
  user_id: number;
  user_name: string;
  start_date: string;
  end_date: string;
  half_day: boolean;
  status: LeaveStatus;
  work_from_home: boolean;
  leave_type: LeaveType | null;
};

function toLeave(item: LeaveItemResponse): Leave {
  return {
    id: item.id,
    userId: item.user_id,
    userName: item.user_name,
    leaveType: item.leave_type,
    startDate: item.start_date,
    endDate: item.end_date,
    halfDay: item.half_day,
    days: item.days,
    reason: item.reason,
    status: item.status,
    createdAt: item.created_at,
    decidedBy: item.decided_by,
    decidedAt: item.decided_at,
    decisionNote: item.decision_note,
  };
}

async function errorDetail(response: Response, fallback: string): Promise<string> {
  const body = await response.json().catch(() => null);
  if (typeof body?.detail === "string") return body.detail;
  // A pydantic validation error: a list of {msg}.
  if (Array.isArray(body?.detail) && typeof body.detail[0]?.msg === "string") {
    return body.detail[0].msg.replace(/^Value error, /, "");
  }
  return fallback;
}

async function getJson<T>(path: string, fallback: string): Promise<T> {
  const response = await apiFetch(path);
  if (!response.ok) throw new Error(await errorDetail(response, fallback));
  return response.json();
}

async function postJson<T>(path: string, payload: unknown, fallback: string): Promise<T> {
  const response = await apiFetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) throw new Error(await errorDetail(response, fallback));
  return response.json();
}

export async function fetchLeaveAccess(): Promise<LeaveAccess> {
  const body = await getJson<{ can_approve: boolean; can_apply: boolean; can_manage_holidays: boolean }>(
    "/admin/leave/access",
    "Couldn't load your leave access",
  );
  return { canApprove: body.can_approve, canApply: body.can_apply, canManageHolidays: body.can_manage_holidays };
}

export async function fetchMyLeave(): Promise<Leave[]> {
  return (await getJson<LeaveItemResponse[]>("/admin/leave/mine", "Couldn't load your leave")).map(toLeave);
}

export async function fetchLeaveRequests(): Promise<Leave[]> {
  return (await getJson<LeaveItemResponse[]>("/admin/leave/requests", "Couldn't load leave requests")).map(toLeave);
}

export async function fetchLeaveCalendar(year: number, month: number): Promise<CalendarLeave[]> {
  const items = await getJson<CalendarLeaveResponse[]>(
    `/admin/leave/calendar?year=${year}&month=${month}`,
    "Couldn't load the leave calendar",
  );
  return items.map((item) => ({
    id: item.id,
    userId: item.user_id,
    userName: item.user_name,
    startDate: item.start_date,
    endDate: item.end_date,
    halfDay: item.half_day,
    status: item.status,
    workFromHome: item.work_from_home,
    leaveType: item.leave_type,
  }));
}

function toTodayPerson(item: TodayPersonResponse): TodayPerson {
  return { userId: item.user_id, userName: item.user_name, halfDay: item.half_day, workFromHome: item.work_from_home };
}

export async function fetchLeaveToday(): Promise<LeaveToday> {
  const body = await getJson<{
    date: string;
    is_sunday: boolean;
    holiday: string | null;
    people: TodayPersonResponse[];
    me: TodayPersonResponse | null;
  }>("/admin/leave/today", "Couldn't load who is off today");
  return {
    date: body.date,
    isSunday: body.is_sunday,
    holiday: body.holiday,
    people: body.people.map(toTodayPerson),
    me: body.me ? toTodayPerson(body.me) : null,
  };
}

export async function fetchHolidays(year: number): Promise<Holiday[]> {
  return getJson<Holiday[]>(`/admin/leave/holidays?year=${year}`, "Couldn't load the holidays");
}

export async function addHoliday(date: string, name: string): Promise<Holiday> {
  return postJson<Holiday>("/admin/leave/holidays/add", { date, name }, "Couldn't add the holiday.");
}

export async function removeHoliday(id: number): Promise<void> {
  await postJson<{ message: string }>("/admin/leave/holidays/remove", { id }, "Couldn't remove the holiday.");
}

export type ApplyLeavePayload = {
  leaveType: LeaveType;
  startDate: string;
  endDate: string;
  halfDay: boolean;
  reason: string;
};

export async function applyForLeave(payload: ApplyLeavePayload): Promise<Leave> {
  return toLeave(
    await postJson<LeaveItemResponse>(
      "/admin/leave/apply",
      {
        leave_type: payload.leaveType,
        start_date: payload.startDate,
        end_date: payload.endDate,
        half_day: payload.halfDay,
        reason: payload.reason,
      },
      "Couldn't submit your leave request. Please try again.",
    ),
  );
}

export async function cancelLeave(id: number): Promise<Leave> {
  return toLeave(await postJson<LeaveItemResponse>("/admin/leave/cancel", { id }, "Couldn't cancel the request."));
}

export async function decideLeave(id: number, approve: boolean, note: string): Promise<Leave> {
  return toLeave(
    await postJson<LeaveItemResponse>("/admin/leave/decide", { id, approve, note }, "Couldn't save the decision."),
  );
}

// "YYYY-MM-DD" for a local calendar date, without going through UTC.
export function isoDate(year: number, monthIndex: number, day: number): string {
  return `${year}-${String(monthIndex + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

export function describeLeaveDates(leave: { startDate: string; endDate: string; halfDay: boolean }): string {
  const fmt = (value: string) => {
    const [y, m, d] = value.split("-");
    return `${d}/${m}/${y}`;
  };
  if (leave.startDate === leave.endDate) return leave.halfDay ? `${fmt(leave.startDate)} (half day)` : fmt(leave.startDate);
  return `${fmt(leave.startDate)} – ${fmt(leave.endDate)}`;
}
