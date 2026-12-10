"use client";

// ---------------------------------------------------------------------------
// <LeavePageClient> — /admin/leave
// ---------------------------------------------------------------------------
// A "Today" strip on top: who is off or working from home today, and
// whether today is a Sunday or company holiday. Then three tabs:
//   - My leave: apply, and see/cancel your own requests. Everyone.
//   - Team calendar: who is off each day of a month, colour-coded: Sundays
//     and company holidays stand out, work from home has its own colour.
//     Everyone sees approved leave; approvers also see pending requests
//     (dashed) and the type. Below it, the year's company holidays, which
//     Administrators add and remove.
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
  addHoliday,
  fetchHolidays,
  fetchLeaveAccess,
  fetchLeaveCalendar,
  fetchLeaveToday,
  removeHoliday,
  fetchLeaveRequests,
  fetchMyLeave,
  isoDate,
  type CalendarLeave,
  type Holiday,
  type Leave,
  type LeaveToday,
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
  return offsetIso(0);
}

// The date `days` from today (negative for the past), as yyyy-mm-dd.
function offsetIso(days: number): string {
  const now = new Date();
  const day = new Date(now.getFullYear(), now.getMonth(), now.getDate() + days);
  return isoDate(day.getFullYear(), day.getMonth(), day.getDate());
}

// "Thu 10 Dec 2026", for the summary under the date fields.
function longDate(value: string): string {
  return new Date(`${value}T00:00:00`).toLocaleDateString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

// Calendar days from start to end, inclusive. The backend's count (which
// leaves out Sundays and company holidays) is what the table shows.
function calendarDays(start: string, end: string): number {
  const ms = new Date(`${end}T00:00:00`).getTime() - new Date(`${start}T00:00:00`).getTime();
  return Math.round(ms / 86_400_000) + 1;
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
      .catch(() => setAccess({ canApprove: false, canApply: true, canManageHolidays: false }));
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

      <TodayStrip />

      {/* .flowPage: the whole page scrolls, instead of squeezing the table
          under the apply form down to a row. */}
      <div className={styles.flowPage}>
        {tab === "mine" && <MyLeaveTab canApply={access?.canApply ?? true} />}
        {tab === "calendar" && (
          <TeamCalendarTab
            canApprove={access?.canApprove ?? false}
            canManageHolidays={access?.canManageHolidays ?? false}
          />
        )}
        {tab === "requests" && access?.canApprove && <RequestsTab />}
      </div>
    </>
  );
}

// --- Today ------------------------------------------------------------------------

function TodayStrip() {
  const [today, setToday] = useState<LeaveToday | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchLeaveToday()
      .then((data) => {
        if (!cancelled) setToday(data);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  if (!today) return null;

  const off = today.people.filter((person) => !person.workFromHome);
  const remote = today.people.filter((person) => person.workFromHome);
  const names = (people: typeof off) =>
    people.map((person) => `${person.userName}${person.halfDay ? " (½ day)" : ""}`).join(", ");
  const dayLabel = new Date(`${today.date}T00:00:00`).toLocaleDateString("en-GB", {
    weekday: "long",
    day: "numeric",
    month: "long",
  });

  return (
    <section className={styles.leaveToday} aria-label="Today">
      <div className={styles.leaveTodayHeading}>
        <span className={styles.leaveTodayDate}>Today · {dayLabel}</span>
        {today.holiday && <span className={styles.leaveTodayHoliday}>Company holiday: {today.holiday}</span>}
        {!today.holiday && today.isSunday && <span className={styles.leaveTodaySunday}>Sunday</span>}
      </div>
      {today.me && (
        <p className={styles.leaveTodayMe}>
          {today.me.workFromHome
            ? "You're working from home today."
            : `You're on leave today${today.me.halfDay ? " (half day)" : ""}.`}
        </p>
      )}
      <div className={styles.leaveTodayPeople}>
        {off.length > 0 && (
          <span>
            <span className={`${styles.leaveLegendSwatch} ${styles.leaveChipOff}`} aria-hidden="true" />
            Off: {names(off)}
          </span>
        )}
        {remote.length > 0 && (
          <span>
            <span className={`${styles.leaveLegendSwatch} ${styles.leaveChipWfh}`} aria-hidden="true" />
            Working from home: {names(remote)}
          </span>
        )}
        {off.length === 0 && remote.length === 0 && !today.holiday && !today.isSunday && (
          <span>Nobody is on leave today.</span>
        )}
      </div>
    </section>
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

  // "One day" shows a single date field; "Several days" shows first and last.
  const [multiDay, setMultiDay] = useState(false);
  // Half day only exists in "One day" mode, where its checkbox is shown.
  const isHalfDay = !multiDay && halfDay;

  function pickSingleDay(value: string) {
    setStartDate(value);
    setEndDate(value);
  }

  function switchMode(several: boolean) {
    setMultiDay(several);
    if (several) {
      // Start the range one day long; the person then moves the last day.
      if (endDate < startDate) setEndDate(startDate);
    } else {
      setEndDate(startDate);
    }
  }

  const quickPicks = [
    { label: "Yesterday", value: offsetIso(-1) },
    { label: "Today", value: offsetIso(0) },
    { label: "Tomorrow", value: offsetIso(1) },
  ];

  const summary =
    startDate && endDate && endDate >= startDate
      ? startDate === endDate
        ? `${longDate(startDate)}${isHalfDay ? " · half day" : " · 1 day"}`
        : `${longDate(startDate)} → ${longDate(endDate)} · ${calendarDays(startDate, endDate)} calendar days`
      : null;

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
        halfDay: isHalfDay,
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
            <span className={styles.formLabel}>How long</span>
            <div className={`${styles.viewToggle} ${styles.leaveDateMode}`} role="radiogroup" aria-label="How long">
              {[
                { several: false, label: "One day" },
                { several: true, label: "Several days" },
              ].map((option) => (
                <button
                  key={option.label}
                  type="button"
                  role="radio"
                  aria-checked={multiDay === option.several}
                  onClick={() => switchMode(option.several)}
                  disabled={saving}
                  className={`${styles.viewToggleButton} ${multiDay === option.several ? styles.viewToggleButtonActive : ""}`}
                >
                  {option.label}
                </button>
              ))}
            </div>
          </div>

          {multiDay ? (
            <>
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
            </>
          ) : (
            <>
              <div>
                <label htmlFor="leaveDay" className={styles.formLabel}>
                  Day<span className={styles.requiredMark}>*</span>
                </label>
                <input
                  id="leaveDay"
                  type="date"
                  value={startDate}
                  onChange={(event) => pickSingleDay(event.target.value)}
                  className={styles.formInput}
                  disabled={saving}
                />
                <div className={styles.leaveQuickPicks}>
                  {quickPicks.map((pick) => (
                    <button
                      key={pick.label}
                      type="button"
                      onClick={() => pickSingleDay(pick.value)}
                      disabled={saving}
                      aria-pressed={startDate === pick.value}
                      className={`${styles.leaveQuickPick} ${startDate === pick.value ? styles.leaveQuickPickActive : ""}`}
                    >
                      {pick.label}
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <span className={styles.formLabel}>Half day</span>
                <label className={styles.sectionChecklistItem}>
                  <input
                    type="checkbox"
                    checked={halfDay}
                    disabled={saving}
                    onChange={(event) => setHalfDay(event.target.checked)}
                    className={styles.selectCheckbox}
                  />
                  <span>Only half of this day</span>
                </label>
              </div>
            </>
          )}

          {summary && (
            <p className={`${styles.formGridFullSpan} ${styles.leaveSelectionSummary}`} aria-live="polite">
              {summary}
            </p>
          )}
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

      <h2 className={`${styles.leaveCalendarTitle} ${styles.leaveHistoryTitle}`}>Your requests</h2>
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

// The chip colour: work from home apart from time off, and for approvers
// (who see the type) sick apart from the rest.
function chipClass(leave: CalendarLeave): string {
  if (leave.workFromHome) return styles.leaveChipWfh;
  if (leave.leaveType === "sick") return styles.leaveChipSick;
  return styles.leaveChipOff;
}

function TeamCalendarTab({ canApprove, canManageHolidays }: { canApprove: boolean; canManageHolidays: boolean }) {
  const [month, setMonth] = useState(() => {
    const now = new Date();
    return { year: now.getFullYear(), index: now.getMonth() };
  });
  const [leaves, setLeaves] = useState<CalendarLeave[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [holidays, setHolidays] = useState<Holiday[]>([]);
  const [holidaysVersion, setHolidaysVersion] = useState(0);

  useEffect(() => {
    let cancelled = false;
    fetchHolidays(month.year)
      .then((items) => {
        if (!cancelled) setHolidays(items);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [month.year, holidaysVersion]);

  const holidayByDate = useMemo(() => new Map(holidays.map((holiday) => [holiday.date, holiday.name])), [holidays]);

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
      <div className={styles.leaveLegend}>
        <span>
          <span className={`${styles.leaveLegendSwatch} ${styles.leaveChipOff}`} aria-hidden="true" />
          On leave
        </span>
        {canApprove && (
          <span>
            <span className={`${styles.leaveLegendSwatch} ${styles.leaveChipSick}`} aria-hidden="true" />
            Sick
          </span>
        )}
        <span>
          <span className={`${styles.leaveLegendSwatch} ${styles.leaveChipWfh}`} aria-hidden="true" />
          Work from home
        </span>
        {canApprove && (
          <span>
            <span className={`${styles.leaveLegendSwatch} ${styles.leaveCalendarChipPending}`} aria-hidden="true" />
            Pending
          </span>
        )}
        <span>
          <span className={`${styles.leaveLegendSwatch} ${styles.leaveLegendHoliday}`} aria-hidden="true" />
          Company holiday
        </span>
        <span>
          <span className={`${styles.leaveLegendSwatch} ${styles.leaveLegendSunday}`} aria-hidden="true" />
          Sunday
        </span>
      </div>
      {error && (
        <p role="alert" className={styles.formError}>
          {error}
        </p>
      )}

      <div className={styles.leaveCalendarGrid} aria-busy={loading}>
        {WEEKDAYS.map((day) => (
          <div
            key={day}
            className={`${styles.leaveCalendarWeekday} ${day === "Sun" ? styles.leaveCalendarWeekdaySunday : ""}`}
          >
            {day}
          </div>
        ))}
        {cells.map((day, position) => {
          if (day === null) return <div key={`blank-${position}`} className={styles.leaveCalendarBlank} />;
          const off = leaves.filter((leave) => leave.startDate <= day && leave.endDate >= day);
          const holiday = holidayByDate.get(day);
          // Monday-first grid, so Sunday is the last column.
          const isSunday = position % 7 === 6;
          const dayClasses = [
            styles.leaveCalendarDay,
            isSunday ? styles.leaveCalendarSunday : "",
            holiday ? styles.leaveCalendarHoliday : "",
            day === today ? styles.leaveCalendarToday : "",
          ].join(" ");
          return (
            <div key={day} className={dayClasses}>
              <span className={styles.leaveCalendarDate}>
                {Number(day.slice(8))}
                {day === today && <span className={styles.leaveCalendarTodayTag}>Today</span>}
              </span>
              {holiday && (
                <span className={styles.leaveCalendarHolidayName} title={holiday}>
                  {holiday}
                </span>
              )}
              {off.map((leave) => (
                <span
                  key={leave.id}
                  className={`${styles.leaveCalendarChip} ${chipClass(leave)} ${leave.status === "pending" ? styles.leaveCalendarChipPending : ""}`}
                  title={[
                    leave.userName,
                    leave.workFromHome
                      ? "work from home"
                      : leave.leaveType
                        ? `${LEAVE_TYPE_LABEL[leave.leaveType]} leave`
                        : "on leave",
                    leave.halfDay ? "half day" : "",
                    leave.status === "pending" ? "pending approval" : "",
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                >
                  {leave.userName}
                  {leave.workFromHome ? " · WFH" : ""}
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

      <HolidaysPanel
        year={month.year}
        holidays={holidays}
        canManage={canManageHolidays}
        onChanged={() => setHolidaysVersion((version) => version + 1)}
      />
    </>
  );
}

function HolidaysPanel({
  year,
  holidays,
  canManage,
  onChanged,
}: {
  year: number;
  holidays: Holiday[];
  canManage: boolean;
  onChanged: () => void;
}) {
  const [date, setDate] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleAdd(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (!date || !name.trim()) return setError("Pick a date and give the holiday a name.");
    setBusy(true);
    try {
      await addHoliday(date, name.trim());
      setDate("");
      setName("");
      onChanged();
    } catch (caught) {
      setError(errorText(caught, "Couldn't add the holiday."));
    } finally {
      setBusy(false);
    }
  }

  async function handleRemove(holiday: Holiday) {
    if (!window.confirm(`Remove ${holiday.name} (${describeLeaveDates({ startDate: holiday.date, endDate: holiday.date, halfDay: false })}) as a holiday?`)) return;
    setBusy(true);
    setError(null);
    try {
      await removeHoliday(holiday.id);
      onChanged();
    } catch (caught) {
      setError(errorText(caught, "Couldn't remove the holiday."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className={styles.leaveHolidays} aria-labelledby="company-holidays-title">
      <h2 id="company-holidays-title" className={styles.leaveCalendarTitle}>
        Company holidays {year}
      </h2>
      {canManage && (
        <form onSubmit={handleAdd} noValidate className={styles.leaveHolidayForm}>
          <input
            type="date"
            aria-label="Holiday date"
            value={date}
            onChange={(event) => setDate(event.target.value)}
            className={styles.formInput}
            disabled={busy}
          />
          <input
            type="text"
            aria-label="Holiday name"
            placeholder="e.g. Diwali"
            maxLength={120}
            value={name}
            onChange={(event) => setName(event.target.value)}
            className={styles.formInput}
            disabled={busy}
          />
          <Button type="submit" variant="primary" disabled={busy}>
            Add holiday
          </Button>
        </form>
      )}
      {error && (
        <p role="alert" className={styles.formError}>
          {error}
        </p>
      )}
      {holidays.length === 0 ? (
        <p className={styles.pageSubtext}>
          No company holidays marked for {year} yet.{canManage ? " Add them above; everyone will see them here." : ""}
        </p>
      ) : (
        <ul className={styles.leaveHolidayList}>
          {holidays.map((holiday) => (
            <li key={holiday.id} className={styles.leaveHolidayItem}>
              <span className={styles.leaveHolidayDate}>
                {new Date(`${holiday.date}T00:00:00`).toLocaleDateString("en-GB", {
                  weekday: "short",
                  day: "numeric",
                  month: "short",
                })}
              </span>
              <span>{holiday.name}</span>
              {canManage && (
                <button
                  type="button"
                  onClick={() => void handleRemove(holiday)}
                  disabled={busy}
                  className={`${styles.triggerButtonBase} ${styles.deleteTriggerButton}`}
                >
                  Remove
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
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
