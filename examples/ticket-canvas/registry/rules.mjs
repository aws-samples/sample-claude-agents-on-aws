// Rules for the ticket canvas. Read-only for the agent: pages import these and never restate them.
const FIRST_RESPONSE_TARGET_HOURS = { P1: 1, P2: 4, P3: 8, P4: 24 };
const NEXT = {
  NEW: ["TRIAGED"],
  TRIAGED: ["IN_PROGRESS", "WAITING"],
  IN_PROGRESS: ["WAITING", "RESOLVED"],
  WAITING: ["IN_PROGRESS", "RESOLVED"],
  RESOLVED: ["CLOSED", "IN_PROGRESS"],
  CLOSED: [],
};

export const priorities = Object.keys(FIRST_RESPONSE_TARGET_HOURS);
export const statuses = Object.keys(NEXT);
export const label = (s) => s.replaceAll("_", " ").toLowerCase();
export const nextStatuses = (status) => NEXT[status] ?? [];
export const firstResponseTarget = (priority) => FIRST_RESPONSE_TARGET_HOURS[priority] ?? null;

// "breached" | "at risk" | "ok" | "not recorded". A ticket with no response yet is judged on its age.
export function slaState(ticket) {
  const target = firstResponseTarget(ticket.priority);
  if (target === null) return "not recorded";
  const elapsed = ticket.firstResponseHours ?? ticket.openedHoursAgo;
  if (elapsed > target) return "breached";
  if (ticket.firstResponseHours == null && elapsed >= target * 0.75) return "at risk";
  return "ok";
}
