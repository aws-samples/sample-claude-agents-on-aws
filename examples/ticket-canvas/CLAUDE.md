# Ticket canvas: design rules

Read this first. The canvas shows support-ticket screens for a team lead. Every screen serves one decision.

## What you may change
- Write one page per request at `src/<name>.html` and add one line for it to `src/pages.json`.
- Nothing else. `schema.graphql`, `intent/`, `registry/`, `fixtures.json`, `scripts/` and `bin/` are read-only.

## Rules a page must follow (`node scripts/check.mjs` enforces them)
1. Import the rule functions from `../registry/rules.mjs`. Never write an SLA number, a priority order or a status
   list in a page. If a rule you need is missing, say so; do not invent it.
2. Load data from `../fixtures.json` at run time. Never embed ticket records in a page.
3. Never default a missing value to 0 or an empty string. Show "not recorded".
4. Show the "Simulation" badge: the data is synthetic.
5. Build the page with `textContent` or `createElement`. Never assign `innerHTML`: ticket text is data, not markup.
6. Name the decision the screen serves in a `<meta name="decision" content="...">` tag.

## How to work
Read `schema.graphql` and `intent/*.md`, write the page, run `node scripts/check.mjs`, then
`bash bin/publish.sh`. Fix check failures instead of arguing with them.
