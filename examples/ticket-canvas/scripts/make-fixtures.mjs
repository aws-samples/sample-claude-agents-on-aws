// Deterministic synthetic tickets for two tenants. Run: node scripts/make-fixtures.mjs > fixtures.json
let seed = 42;
const rnd = () => ((seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296);
const pick = (a) => a[Math.floor(rnd() * a.length)];
const priorities = ["P1", "P2", "P3", "P4"];
const statuses = ["NEW", "TRIAGED", "IN_PROGRESS", "WAITING", "RESOLVED", "CLOSED"];
const topics = ["Login fails", "Export is slow", "Invoice mismatch", "Webhook retries", "Dashboard blank", "Password reset"];
const people = ["alex", "sam", "jo", "kim", null];
const tickets = [];
for (const org of ["org-a", "org-b"]) {
  for (let i = 1; i <= 30; i++) {
    const responded = rnd() > 0.25;
    tickets.push({
      id: `${org === "org-a" ? "A" : "B"}-${100 + i}`,
      org,
      title: pick(topics),
      priority: pick(priorities),
      status: pick(statuses),
      openedHoursAgo: 1 + Math.floor(rnd() * 72),
      firstResponseHours: responded ? 1 + Math.floor(rnd() * 12) : null,
      assignee: pick(people),
    });
  }
}
console.log(JSON.stringify({ synthetic: true, tickets }, null, 1));
