"use client";

// ---------------------------------------------------------------------------
// <ViewAsMenu> / <ImpersonationBanner> — the top bar's "view as" controls
// ---------------------------------------------------------------------------
// ViewAsMenu is a dropdown, shown to Administrators only, of every active team
// member and client they can view the app as (lib/impersonation.ts). Picking
// one swaps this tab's session and reloads, so every page starts fresh as
// that user. While that lasts, ImpersonationBanner takes its place and says
// whose view this is, with a button back to the Administrator's own session.
// The backend decides who may do this; hiding the menu is only tidiness.
import { useEffect, useState } from "react";
import { stopImpersonation } from "@/lib/auth";
import { fetchImpersonationTargets, impersonate, type ImpersonationTarget } from "@/lib/impersonation";
import styles from "@/styles/dashboard.module.css";

export function ViewAsMenu() {
  const [targets, setTargets] = useState<ImpersonationTarget[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchImpersonationTargets()
      .then((data) => {
        if (!cancelled) setTargets(data);
      })
      .catch((err: Error) => {
        if (!cancelled) setError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleChange(value: string) {
    const target = targets?.find((item) => String(item.userId) === value);
    if (!target) return;
    setBusy(true);
    setError(null);
    try {
      window.location.assign(await impersonate(target));
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  if (!targets || targets.length === 0) {
    return error ? <span className={styles.viewAsError}>{error}</span> : null;
  }

  const team = targets.filter((target) => target.kind === "team");
  const clients = targets.filter((target) => target.kind === "client");

  return (
    <>
      <select
        className={styles.viewAsSelect}
        aria-label="View as another user"
        value=""
        disabled={busy}
        onChange={(event) => handleChange(event.target.value)}
        title={error ?? undefined}
      >
        <option value="">View as…</option>
        {team.length > 0 && (
          <optgroup label="Team">
            {team.map((target) => (
              <option key={target.userId} value={target.userId}>
                {target.name} ({target.mail})
              </option>
            ))}
          </optgroup>
        )}
        {clients.length > 0 && (
          <optgroup label="Clients">
            {clients.map((target) => (
              <option key={target.userId} value={target.userId}>
                {target.name} ({target.mail})
              </option>
            ))}
          </optgroup>
        )}
      </select>
      {error && <span className={styles.viewAsError}>{error}</span>}
    </>
  );
}

export function ImpersonationBanner({ name }: { name: string }) {
  function handleStop() {
    stopImpersonation();
    window.location.assign("/admin");
  }

  return (
    <span className={styles.impersonationBanner} role="status">
      <span className={styles.impersonationLabel}>Viewing as {name}</span>
      <button type="button" className={styles.impersonationStop} onClick={handleStop}>
        Stop
      </button>
    </span>
  );
}
