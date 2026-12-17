# Why SLAs are computed by rules, not written in pages

A first-response target depends on priority. Teams revise the targets, so they live in one place
(`registry/rules.mjs`) and every screen reads them from there. A screen that restates a number goes stale
silently and two screens can disagree about the same ticket.
