---
name: statute-survey
description: >-
  Run a verified multi-state statutory survey using the statute_ops Python pipeline.
  Locks conduct scope and columns upfront, captures official state legislature snapshots,
  distills structured findings with verbatim quotes, and verifies each row with
  deterministic checks and an isolated blind judge.
user-invocable: true
---

# statute-survey

Run a multi-state statutory survey through `statute_ops.runner` instead of ad-hoc web fetching or manual browser scraping. Python owns state, fetches, hard caps, and validation; the Codex CLI handles citation discovery, schema-locked distillation, and blind verification.

## When this skill applies

- Mapping one discrete statutory topic (such as wiretapping, public records, or biometric privacy) across multiple U.S. states.
- Producing structured, citation-verified tables anchored to captured official legislature text.

## When this skill does not apply

- Single-state lookups (read the state statute directly).
- Broad common-law subjects not anchored to discrete statutes (for example, negligence).
- Case-law research, legal opinions, or enforceability calls.

## Intake modes

The survey uses codified statutes from official state legislature sites only. It does no case-law checking. Lexis PAW portals and New Mexico’s `nmonesource.com` remain official sources. When automated retrieval is blocked, use a browser or Skydive and leave any CAPTCHA to the operator.

By default, one bounded search call per validated state checks the state's official domains for missing companion sections in split chapters and repairs malformed discovery URLs. If the bundle grows, Python extracts and validates the row once more. Use `--skip-completeness` to skip only this search. Always validate and judge new findings.

## Lawyer-First Boundary Calibration

1. Scout 5 to 8 states with a provisional brief. Read the official sections before consulting any third-party chart.
2. Present the 3 to 5 hardest statutory edge cases neutrally. Ask about the lawyer’s actual scenario, for example whether the survey covers Zoom calls alone or recording generally. Show what changes between scenarios without recommending a bucket. Let the lawyer decide each boundary.
3. Translate those decisions into plain-English `baseline_rule` and `boundary_examples` for each column in `brief.json`. Set `require_in_section` for any rule a universal survey must capture. Confirm the locked rules with the lawyer, then run all 50 states.
4. Only after blind judging finishes, and only if the user asks, offer to compare existing third-party 50-state surveys. Use differences to spot missing companion sections or statutory versus case-law splits. Keep third-party answers out of the evidence.

## Workflow

1. **Lock the brief:** Confirm topic, `conduct_scope`, `exclusions`, `universality` (`universal` or `patchwork`), and the closed column schema (`name`, `question`, `allowed_values`) with the user. Write a JSON brief matching `ResearchBrief` in `statute_ops/intake.py`, or use `--topic-preset wiretapping`.
2. **Run Pass 1 then Pass 2:** Execute `python -m statute_ops.runner` with `--states`, `--db`, `--snapshots-dir`, `--output-json`, and optional `--concurrency 3` (per-host serialized) and `--visible-browser` (for sites blocking headless Chrome). Use the calibration states for the initial smoke test.
3. **Report deterministic results:** Present counts from `summarize_db` (`found`, `confirmed_absence`, `blocked_needs_browser`, `site_unreachable`, `unusable_source`, `failed_judge`, `failed_validation`) and link the auto-generated Markdown table (`<output>.md`, with hyperlinked citations) and JSON export. Never mark a state `found` from search snippets or third-party aggregators.
4. **Handle gated and outage states:** Flag `site_unreachable` states as transitory outages to recheck later, and report `blocked_needs_browser` states (such as Lexis CAPTCHA hosts) cleanly to the user; never bypass anti-bot challenges.
