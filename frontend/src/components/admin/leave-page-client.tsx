"use client";

// ---------------------------------------------------------------------------
// <LeavePageClient> — /admin/leave
// ---------------------------------------------------------------------------
// Three tabs:
//   - My leave: apply, and see/cancel your own requests. Everyone.
//   - Team calendar: who is off each day of a month. Everyone sees approved
//     leave; approvers also see pending requests (faded) and the type.
//   - Requests: approve or reject, with an optional note. Approvers only
//     (the "leave" section, or the Administrator role).
// The backend (routes/leave.py) enforces all of this; the tabs only follow it.
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Button } from "@/components/button";
import { formatDateTime } from "@/lib/format-date";
import {
  LEAVE_STATUS_LABEL,
  LEAVE_TYPE_LABEL,
  LEAVE_TYPE_OPTIONS,
  applyForLeave,
  cancelLeave,
  decideLeave,
  describeLeaveDates,
  fetchLeaveAccess,
  fetchLeaveCalendar,
  fetchLeaveRequests,
  fetchMyLeave,
  isoDate,
  type CalendarLeave,
  type Leave,
  type LeaveAccess,
  type LeaveStatus,
  type LeaveType,
} from "@/lib/leave";
import styles from "@/styles/dashboard.module.css";

type Tab = "mine" | "calendar" | "requests";

const STATUS_COLOR: Record<LeaveStatus, string> = {
  pending: styles.statusProcessing,
  approved: styles.statusCompleted,
  rejected: styles.statusCancelled,
  cancelled: styles.statusCancelled,
};

function todayIso(): string {
  const now = new Date();
  return isoDate(now.getFullYear(), now.getMonth(), now.getDate());
}

function daysLabel(days: number): string {
  return days === 1 ? "1 day" : `${days} days`;
}

function errorText(caught: unknown, fallback: string): string {
  return caught instanceof Error ? caught.message : fallback;
}

export function LeavePageClient() {
  const [access, setAccess] = useState<LeaveAccess | null>(null);
  const [tab, setTab] = useState<Tab>("mine");

  useEffect(() => {
    fetchLeaveAccess()
      .then(setAccess)
      .catch(() => setAccess({ canApprove: false, canApply: true }));
  }, []);

  const tabs: { value: Tab; label: string }[] = [
    { value: "mine", label: "My leave" },
    { value: "calendar", label: "Team calendar" },
    ...(access?.canApprove ? [{ value: "requests" as Tab, label: "Requests" }] : []),
  ];

  return (
    <>
      <div className={styles.pageHeaderWithTabs}>
        <h1 className={styles.pageHeading}>Leave</h1>
        <div className={styles.viewToggle} role="tablist" aria-label="Leave section">
          {tabs.map((option) => (
            <button
              key={option.value}
              type="button"
              role="tab"
              aria-selected={tab === option.value}
              onClick={() => setTab(option.value)}
              className={`${styles.viewToggleButton} ${tab === option.value ? styles.viewToggleButtonActive : ""}`}
            >
              {option.label}
            </button>
          ))}
        </div>
      </div>

      {tab === "mine" && <MyLeaveTab canApply={access?.canApply ?? true} />}
      {tab === "calendar" && <TeamCalendarTab canApprove={access?.canApprove ?? false} />}
      {tab === "requests" && access?.canApprove && <RequestsTab />}
    </>
  );
}

// --- My leave ---------------------------------------------------------------------

function MyLeaveTab({ canApply }: { canApply: boolean }) {
  const [leaves, setLeaves] = useState<Leave[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [leaveType, setLeaveType] = useState<LeaveType>("casual");
  const [startDate, setStartDate] = useState(todayIso());
  const [endDate, setEndDate] = useState(todayIso());
  const [halfDay, setHalfDay] = useState(false);
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      setLeaves(await fetchMyLeave());
      setLoadError(null);
    } catch (caught) {
      setLoadError(errorText(caught, "Couldn't load your leave."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    queueMicrotask(() => void load());
  }, [load]);

  const singleDay = startDate === endDate;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!startDate || !endDate) return setError("Pick the first and last day of your leave.");
    if (endDate < startDate) return setError("The last day can't be before the first.");
    setSaving(true);
    try {
      const leave = await applyForLeave({
        leaveType,
        startDate,
        endDate,
        halfDay: singleDay && halfDay,
        reason,
      });
      setLeaves((previous) => [leave, ...previous]);
      setReason("");
      setHalfDay(false);
      setNotice("Leave requested. You'll be notified when it's approved or rejected.");
    } catch (caught) {
      setError(errorText(caught, "Couldn't submit your leave request. Please try again."));
    } finally {
      setSaving(false);
    }
  }

  async function handleCancel(leave: Leave) {
    if (!window.confirm(`Cancel your leave request for ${describeLeaveDates(leave)}?`)) return;
    setBusyId(leave.id);
    setError(null);
    try {
      const saved = await cancelLeave(leave.id);
      setLeaves((previous) => previous.map((item) => (item.id === saved.id ? saved : item)));
    } catch (caught) {
      setError(errorText(caught, "Couldn't cancel the request."));
    } finally {
      setBusyId(null);
    }
  }

  const today = todayIso();

  return (
    <>
      {canApply ? (
        <form onSubmit={handleSubmit} noValidate className={styles.formGrid}>
          <div>
            <label htmlFor="leaveType" className={styles.formLabel}>
              Type<span className={styles.requiredMark}>*</span>
            </label>
            <select
              id="leaveType"
              value={leaveType}
              onChange={(event) => setLeaveType(event.target.value as LeaveType)}
              className={styles.formInput}
              disabled={saving}
            >
              {LEAVE_TYPE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <span className={styles.formLabel}>Half day</span>
            <label className={styles.sectionChecklistItem}>
              <input
                type="checkbox"
                checked={singleDay && halfDay}
                disabled={!singleDay || saving}
                onChange={(event) => setHalfDay(event.target.checked)}
                className={styles.selectCheckbox}
              />
              <span>{singleDay ? "Only half of this day" : "Only for a single day"}</span>
            </label>
          </div>
          <div>
            <label htmlFor="leaveStart" className={styles.formLabel}>
              First day<span className={styles.requiredMark}>*</span>
            </label>
            <input
              id="leaveStart"
              type="date"
              value={startDate}
              onChange={(event) => {
                const next = event.target.value;
                setStartDate(next);
                if (next && (!endDate || endDate < next)) setEndDate(next);
              }}
              className={styles.formInput}
              disabled={saving}
            />
          </div>
          <div>
            <label htmlFor="leaveEnd" className={styles.formLabel}>
              Last day<span className={styles.requiredMark}>*</span>
            </label>
            <input
              id="leaveEnd"
              type="date"
              value={endDate}
              min={startDate}
              onChange={(event) => setEndDate(event.target.value)}
              className={styles.formInput}
              disabled={saving}
            />
          </div>
          <div className={styles.formGridFullSpan}>
            <label htmlFor="leaveReason" className={styles.formLabel}>
              Reason (only approvers see it)
            </label>
            <textarea
              id="leaveReason"
              rows={2}
              maxLength={1000}
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              className={styles.formTextarea}
              disabled={saving}
            />
          </div>
          <div>
            <Button type="submit" variant="primary" disabled={saving}>
              {saving ? "Submitting…" : "Apply for leave"}
            </Button>
          </div>
          {error && (
            <p role="alert" aria-live="polite" className={`${styles.formGridFullSpan} ${styles.formError}`}>
              {error}
            </p>
          )}
          {notice && (
            <p role="status" className={`${styles.formGridFullSpan} ${styles.formHint}`}>
              {notice}
            </p>
          )}
        </form>
      ) : (
        <p className={styles.pageSubtext}>Sign in with your own account to apply for leave.</p>
      )}

      <div className={styles.tableWrap}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th className={styles.tableHeadCell}>Dates</th>
              <th className={styles.tableHeadCell}>Days</th>
              <th className={styles.tableHeadCell}>Type</th>
              <th className={styles.tableHeadCell}>Status</th>
              <th className={styles.tableHeadCell}>Reply</th>
              <th className={styles.tableHeadCell} aria-label="Actions" />
            </tr>
          </thead>
          <tbody>
            {leaves.map((leave) => {
              const cancellable =
                leave.status === "pending" || (leave.status === "approved" && leave.startDate > today);
              return (
                <tr key={leave.id}>
                  <td className={styles.tableCell}>{describeLeaveDates(leave)}</td>
                  <td className={styles.tableCell}>{daysLabel(leave.days)}</td>
                  <td className={styles.tableCell}>{LEAVE_TYPE_LABEL[leave.leaveType]}</td>
                  <td className={`${styles.tableCell} ${styles.statusText} ${STATUS_COLOR[leave.status]}`}>
                    {LEAVE_STATUS_LABEL[leave.status]}
                  </td>
                  <td className={styles.tableCell}>
                    {leave.decidedBy ? `${leave.decidedBy}${leave.decisionNote ? `: ${leave.decisionNote}` : ""}` : "—"}
                  </td>
                  <td className={styles.tableCell}>
                    {cancellable && (
                      <button
                        type="button"
                        onClick={() => void handleCancel(leave)}
                        disabled={busyId === leave.id}
                        className={`${styles.triggerButtonBase} ${styles.deleteTriggerButton}`}
                      >
                        Cancel
                      </button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {loading && <p className={styles.pageSubtext}>Loading your leave…</p>}
        {loadError && (
          <p role="alert" className={styles.formError}>
            {loadError}
          </p>
        )}
        {!loading && !loadError && leaves.length === 0 && (
          <p className={styles.pageSubtext}>You haven&apos;t applied for any leave yet.</p>
        )}
      </div>
    </>
  );
}

// --- Team calendar ----------------------------------------------------------------

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function TeamCalendarTab({ canApprove }: { canApprove: boolean }) {
  const [month, setMonth] = useState(() => {
    const now = new Date();
    return { year: now.getFullYear(), index: now.getMonth() };
  });
  const [leaves, setLeaves] = useState<CalendarLeave[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    queueMicrotask(() => {
      if (cancelled) return;
      setLoading(true);
      fetchLeaveCalendar(month.year, month.index + 1)
        .then((items) => {
          if (cancelled) return;
          setLeaves(items);
          setError(null);
        })
        .catch((caught) => {
          if (!cancelled) setError(errorText(caught, "Couldn't load the leave calendar."));
        })
        .finally(() => {
          if (!cancelled) setLoading(false);
        });
    });
    return () => {
      cancelled = true;
    };
  }, [month]);

  // Monday-first grid: blanks before the 1st, then each day of the month.
  const cells = useMemo(() => {
    const first = new Date(month.year, month.index, 1);
    const daysInMonth = new Date(month.year, month.index + 1, 0).getDate();
    const leading = (first.getDay() + 6) % 7;
    const result: (string | null)[] = Array.from({ length: leading }, () => null);
    for (let day = 1; day <= daysInMonth; day += 1) result.push(isoDate(month.year, month.index, day));
    while (result.length % 7 !== 0) result.push(null);
    return result;
  }, [month]);

  function shift(by: number) {
    setMonth((previous) => {
      const next = new Date(previous.year, previous.index + by, 1);
      return { year: next.getFullYear(), index: next.getMonth() };
    });
  }

  const title = new Date(month.year, month.index, 1).toLocaleDateString("en-GB", { month: "long", year: "numeric" });
  const today = todayIso();

  return (
    <>
      <div className={styles.leaveCalendarHeader}>
        <Button type="button" variant="tertiary" onClick={() => shift(-1)}>
          ← Previous
        </Button>
        <h2 className={styles.leaveCalendarTitle}>{title}</h2>
        <Button type="button" variant="tertiary" onClick={() => shift(1)}>
          Next →
        </Button>
      </div>
      <p className={styles.pageSubtext}>
        {canApprove
          ? "Approved leave, with pending requests shown faded."
          : "Approved leave across the team."}
      </p>
      {error && (
        <p role="alert" className={styles.formError}>
          {error}
        </p>
      )}

      <div className={styles.leaveCalendarGrid} aria-busy={loading}>
        {WEEKDAYS.map((day) => (
          <div key={day} className={styles.leaveCalendarWeekday}>
            {day}
          </div>
        ))}
        {cells.map((day, position) => {
          if (day === null) return <div key={`blank-${position}`} className={styles.leaveCalendarBlank} />;
          const off = leaves.filter((leave) => leave.startDate <= day && leave.endDate >= day);
          return (
            <div
              key={day}
              className={`${styles.leaveCalendarDay} ${day === today ? styles.leaveCalendarToday : ""}`}
            >
              <span className={styles.leaveCalendarDate}>{Number(day.slice(8))}</span>
              {off.map((leave) => (
                <span
                  key={leave.id}
                  className={`${styles.leaveCalendarChip} ${leave.status === "pending" ? styles.leaveCalendarChipPending : ""}`}
                  title={[
                    leave.userName,
                    leave.leaveType ? `${LEAVE_TYPE_LABEL[leave.leaveType]} leave` : "",
                    leave.halfDay ? "half day" : "",
                    leave.status === "pending" ? "pending approval" : "",
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                >
                  {leave.userName}
                  {leave.halfDay ? " (½)" : ""}
                </span>
              ))}
            </div>
          );
        })}
      </div>
      {!loading && !error && leaves.length === 0 && (
        <p className={styles.pageSubtext}>Nobody is on leave this month.</p>
      )}
    </>
  );
}

// --- Requests (approvers) -----------------------------------------------------------

function RequestsTab() {
  const [leaves, setLeaves] = useState<Leave[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showDecided, setShowDecided] = useState(false);
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [busyId, setBusyId] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      setLeaves(await fetchLeaveRequests());
      setError(null);
    } catch (caught) {
      setError(errorText(caught, "Couldn't load leave requests."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    queueMicrotask(() => void load());
  }, [load]);

  async function decide(leave: Leave, approve: boolean) {
    setBusyId(leave.id);
    setError(null);
    try {
      const saved = await decideLeave(leave.id, approve, notes[leave.id] ?? "");
      setLeaves((previous) => previous.map((item) => (item.id === saved.id ? saved : item)));
    } catch (caught) {
      setError(errorText(caught, "Couldn't save the decision."));
      void load();
    } finally {
      setBusyId(null);
    }
  }

  const pending = leaves.filter((leave) => leave.status === "pending");
  const shown = showDecided ? leaves : pending;

  return (
    <>
      <div className={styles.leaveCalendarHeader}>
        <p className={styles.pageSubtext}>
          {pending.length === 0
            ? "No requests waiting."
            : `${pending.length} ${pending.length === 1 ? "request" : "requests"} waiting for a decision.`}
        </p>
        <label className={styles.sectionChecklistItem}>
          <input
            type="checkbox"
            checked={showDecided}
            onChange={(event) => setShowDecided(event.target.checked)}
            className={styles.selectCheckbox}
          />
          <span>Show decided and cancelled</span>
        </label>
      </div>
      {error && (
        <p role="alert" className={styles.formError}>
          {error}
        </p>
      )}

      <div className={styles.tableWrap}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th className={styles.tableHeadCell}>Person</th>
              <th className={styles.tableHeadCell}>Dates</th>
              <th className={styles.tableHeadCell}>Days</th>
              <th className={styles.tableHeadCell}>Type</th>
              <th className={styles.tableHeadCell}>Reason</th>
              <th className={styles.tableHeadCell}>Applied</th>
              <th className={styles.tableHeadCell}>Status / decision</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((leave) => (
              <tr key={leave.id}>
                <td className={styles.tableCell}>{leave.userName}</td>
                <td className={styles.tableCell}>{describeLeaveDates(leave)}</td>
                <td className={styles.tableCell}>{daysLabel(leave.days)}</td>
                <td className={styles.tableCell}>{LEAVE_TYPE_LABEL[leave.leaveType]}</td>
                <td className={`${styles.tableCell} ${styles.databaseCellClip}`} title={leave.reason}>
                  {leave.reason || "—"}
                </td>
                <td className={styles.tableCell}>{formatDateTime(leave.createdAt)}</td>
                <td className={styles.tableCell}>
                  {leave.status === "pending" ? (
                    <div className={styles.pageHeaderActions}>
                      <input
                        type="text"
                        aria-label={`Note to ${leave.userName}`}
                        placeholder="Note (optional)"
                        maxLength={1000}
                        value={notes[leave.id] ?? ""}
                        onChange={(event) => setNotes((previous) => ({ ...previous, [leave.id]: event.target.value }))}
                        className={styles.formInput}
                        disabled={busyId === leave.id}
                      />
                      <Button
                        type="button"
                        variant="primary"
                        onClick={() => void decide(leave, true)}
                        disabled={busyId === leave.id}
                      >
                        Approve
                      </Button>
                      <button
                        type="button"
                        onClick={() => void decide(leave, false)}
                        disabled={busyId === leave.id}
                        className={`${styles.triggerButtonBase} ${styles.deleteTriggerButton}`}
                      >
                        Reject
                      </button>
                    </div>
                  ) : (
                    <span className={`${styles.statusText} ${STATUS_COLOR[leave.status]}`}>
                      {LEAVE_STATUS_LABEL[leave.status]}
                      {leave.decidedBy && (
                        <span className={styles.formHint}>
                          {" "}
                          · {leave.decidedBy}
                          {leave.decisionNote ? `: ${leave.decisionNote}` : ""}
                        </span>
                      )}
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {loading && <p className={styles.pageSubtext}>Loading requests…</p>}
        {!loading && !error && shown.length === 0 && showDecided && (
          <p className={styles.pageSubtext}>No leave requests yet.</p>
        )}
      </div>
    </>
  );
}
