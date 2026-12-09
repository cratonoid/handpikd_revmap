// ---------------------------------------------------------------------------
// "View as": an Administrator signs in as another user for a while
// ---------------------------------------------------------------------------
// Backed by backend/app/api/routes/authentication.py (impersonation_targets
// and impersonate). The session swap itself lives in lib/auth.ts.
import { apiFetch } from "@/lib/api";
import { startImpersonation } from "@/lib/auth";

export type ImpersonationTarget = {
  userId: number;
  name: string;
  mail: string;
  kind: "team" | "client";
};

type ImpersonationTargetResponse = {
  user_id: number;
  name: string;
  mail: string;
  kind: "team" | "client";
};

async function errorDetail(response: Response, fallback: string): Promise<string> {
  try {
    const data = await response.json();
    return typeof data?.detail === "string" ? data.detail : fallback;
  } catch {
    return fallback;
  }
}

export async function fetchImpersonationTargets(): Promise<ImpersonationTarget[]> {
  const response = await apiFetch("/authentication/impersonation_targets");
  if (!response.ok) {
    throw new Error(await errorDetail(response, "Couldn't load users"));
  }
  const data: ImpersonationTargetResponse[] = await response.json();
  return data.map((item) => ({ userId: item.user_id, name: item.name, mail: item.mail, kind: item.kind }));
}

// Swaps this tab's session to `target` and returns where to send the browser.
export async function impersonate(target: ImpersonationTarget): Promise<string> {
  const response = await apiFetch("/authentication/impersonate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: target.userId }),
  });
  if (!response.ok) {
    throw new Error(await errorDetail(response, "Couldn't switch user"));
  }
  const data: { access_token: string; role: string } = await response.json();
  startImpersonation(data.access_token, data.role, target.name);
  return data.role === "customer" ? "/customer" : "/admin";
}
