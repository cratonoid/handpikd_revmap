// Route: "/admin/leave" — apply for leave, see who's off, and (for
// approvers) approve or reject requests.
import type { Metadata } from "next";
import { LeavePageClient } from "@/components/admin/leave-page-client";

export const metadata: Metadata = { title: "Leave" };

export default function AdminLeavePage() {
  return <LeavePageClient />;
}
