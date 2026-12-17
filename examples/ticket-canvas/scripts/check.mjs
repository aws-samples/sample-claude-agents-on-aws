// The project's own check. Run from the project folder: node scripts/check.mjs
// It rejects a page that restates a rule, embeds data, defaults a missing value, or omits the badge and the decision.
import { readFileSync, readdirSync, existsSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const root = process.cwd();
const problems = [];
const fail = (where, msg) => problems.push(`${where}: ${msg}`);

const rules = await import(pathToFileURL(join(root, "registry/rules.mjs")).href);
const fixtures = JSON.parse(readFileSync(join(root, "fixtures.json"), "utf8"));

// 1. Fixtures match the schema.
if (fixtures.synthetic !== true) fail("fixtures.json", "must be marked synthetic");
for (const t of fixtures.tickets) {
  for (const k of ["id", "org", "title", "priority", "status", "openedHoursAgo"]) {
    if (t[k] === undefined || t[k] === null) fail(`fixtures ${t.id ?? "?"}`, `missing ${k}`);
  }
  if (!rules.priorities.includes(t.priority)) fail(`fixtures ${t.id}`, `bad priority ${t.priority}`);
  if (!rules.statuses.includes(t.status)) fail(`fixtures ${t.id}`, `bad status ${t.status}`);
  if (!Number.isInteger(t.openedHoursAgo)) fail(`fixtures ${t.id}`, "openedHoursAgo must be an integer");
}

// 2. Pages follow the rules.
const srcDir = join(root, "src");
const pages = existsSync(srcDir) ? readdirSync(srcDir).filter((f) => f.endsWith(".html")) : [];
const listed = existsSync(join(srcDir, "pages.json")) ? JSON.parse(readFileSync(join(srcDir, "pages.json"), "utf8")) : [];
for (const p of listed) if (!pages.includes(`${p.name}.html`)) fail("src/pages.json", `lists ${p.name} but src/${p.name}.html is missing`);
for (const f of pages) {
  const name = f.replace(/\.html$/, "");
  const text = readFileSync(join(srcDir, f), "utf8");
  const where = `src/${f}`;
  if (!listed.some((p) => p.name === name)) fail(where, "not listed in src/pages.json");
  if (!/from\s+["']\.\.\/registry\/rules\.mjs["']/.test(text)) fail(where, "must import ../registry/rules.mjs");
  if (/\b(P[1-4])\b["']?\s*[:=]\s*\d/.test(text) || /(sla|target)\w*\s*[:=]\s*[{[]/i.test(text)) fail(where, "restates an SLA target; call firstResponseTarget()");
  if (/["']NEW["']\s*,\s*["']TRIAGED["']/.test(text)) fail(where, "lists statuses itself; use statuses or nextStatuses()");
  if (/["']?id["']?\s*:\s*["'][AB]-\d+["']/.test(text)) fail(where, "embeds ticket data; load ../fixtures.json");
  if (/\?\?\s*0\b|\|\|\s*0\b|\?\?\s*(""|'')|\|\|\s*(""|'')/.test(text)) fail(where, 'defaults a missing value; show "not recorded"');
  if (/\.(innerHTML|outerHTML)\s*=|insertAdjacentHTML|document\.write/.test(text)) fail(where, "builds markup from data; use textContent or createElement");
  if (!/Simulation/.test(text)) fail(where, "must show the Simulation badge");
  if (!/<meta\s+name=["']decision["']\s+content=["'][^"']+["']/.test(text)) fail(where, 'needs <meta name="decision" content="...">');
}

if (problems.length) {
  console.error(problems.map((p) => `- ${p}`).join("\n"));
  console.error(`check failed: ${problems.length} problem(s)`);
  process.exit(1);
}
console.log(`check passed: ${fixtures.tickets.length} tickets, ${pages.length} page(s)`);
