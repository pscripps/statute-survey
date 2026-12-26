---
name: statute-survey
description: >-
  Run a verified multi-state statutory survey using the statute_ops Python pipeline.
  Uses a 4-stage cold-start workflow: lawyer intake, capture-first 50-state official
  retrieval with early CAPTCHA/unresolved surfacing, neutral corpus alignment and
  card preview, and full blind-judged distillation into an Atticus HTML reader.
user-invocable: true
---

# statute-survey

Run a multi-state statutory survey through `statute_ops.runner` instead of ad-hoc web fetching or manual browser scraping. Python owns state, fetches, hard caps, and validation; the Codex CLI handles citation discovery, schema-locked distillation, and blind verification.

## When this skill applies

- Mapping one discrete statutory topic (such as wiretapping, public records, or biometric privacy) across multiple U.S. states.
- Producing a verified, citation-linked interactive map and state cards anchored to captured official legislature text.

## When this skill does not apply

- Single-state lookups (read the state statute directly).
- Broad common-law subjects not anchored to discrete statutes (for example, negligence).
- Case-law research, legal opinions, or enforceability calls.

## Scope and official-source rules

The survey uses codified statutes from official state legislature sites only. It does no case-law checking. Lexis PAW portals and New Mexico’s `nmonesource.com` remain official sources. When automated retrieval is blocked, use a browser or Skydive and leave any CAPTCHA to the operator.

By default, one bounded search call per validated state checks the state's official domains for missing companion sections in split chapters and repairs malformed discovery URLs. If the bundle grows, Python extracts and validates the row once more. Use `--skip-completeness` to skip only this search. Always validate and judge new findings.

Never mark a state `found` from search snippets or third-party aggregators. Require two independent official searches with checked official URLs and explanations before marking `"No state statute found"` (`confirmed_absence`).

## 4-Stage Cold-Start Workflow

### Stage 1: Cold-start intake (`CaptureBrief`)

1. Ask **one question at a time**, with substantive pushback when the scope is vague, overbroad, or blends distinct regimes.
2. Establish the legal domain, the regulated **actor**, the concrete **factual scenario**, the **decision** the survey supports (`lawyer_objective`), and explicit **exclusions**.
3. **Never ask for map buckets or card columns upfront.** Do not design the taxonomy before reading the captured statutes.
4. Restate the locked scope as a tight 2–4 sentence Mutual Understanding and confirm with the lawyer. Save a JSON file matching `CaptureBrief` in `statute_ops/intake.py` (`prompt`, `topic`, `conduct_scope`, `actor`, `exclusions`, `universality`, `lawyer_objective`).

### Stage 2: Capture-first 50-state retrieval (`--capture-only`)

1. Run `python -m statute_ops.runner --capture-only --brief-json capture_brief.json --states <ALL_50> --db <db> --snapshots-dir <snaps> --output-json <capture.json> --concurrency 3 --visible-browser`.
2. Python checkpoints each state as `captured`, `confirmed_absence`, or an unresolved state (`blocked_needs_browser`, `site_unreachable`, `unusable_source`) without distilling or judging yet.
3. **Surface CAPTCHA and unresolved states immediately after Stage 2 capture**, ahead of map population:
   - List every `blocked_needs_browser` state (for example, Lexis PAW or `nmonesource.com`) and offer to run `python -m statute_ops.runner --capture-only --rerun --brief-json capture_brief.json --states <BLOCKED> --db <db> --snapshots-dir <snaps> --output-json <capture.json> --interactive-captcha` so the operator can clear challenges in visible Chrome once.
   - List any `site_unreachable` (transitory outage) or `unusable_source` states cleanly.
   - Note that the lawyer may resolve gated states now or proceed and render later with any remaining unresolved state plainly marked (`Portal access required`, `Official site temporarily unreachable`, `Incomplete capture`).

### Stage 3: Neutral corpus alignment & card preview (`ResearchBrief`)

1. Read the captured disk snapshots directly across the corpus (never rely on third-party charts or memory).
2. Present recurring statutory patterns and the real boundary/edge cases **neutrally** (zero leading recommendations), showing what changes under each framing so the lawyer decides every boundary.
3. Let the lawyer choose:
   - The **one** map grouping column (`map_column`),
   - 3–5 short card lines (`columns`), and
   - Plain-English `baseline_rule`, `boundary_examples`, and `require_in_section` rules.
4. Write `research_brief.json` matching `ResearchBrief` in `statute_ops/intake.py`.
5. **Preview 1–2 difficult states first:** run `python -m statute_ops.runner --brief-json research_brief.json --states <S1,S2> --db <db> --snapshots-dir <snaps> --output-json <preview.json> --rerun`, then render a standalone preview with `python -m statute_ops.render_html --summary-json <preview.json> --output-html <preview.html> --db <db>` (and inspect a Chrome screenshot) for lawyer approval before running all 50 states.

### Stage 4: Full 50-state distill, blind judge, and standalone render

1. Run `python -m statute_ops.runner --brief-json research_brief.json --states <ALL_50> --db <db> --snapshots-dir <snaps> --output-json <survey_output.json> --concurrency 3`. Python automatically reuses verified `captured` disk bundles during initial preparation (zero re-fetching of already-captured URLs) while keeping Stage-4 `check_statutory_completeness()` active; completeness may fetch newly discovered companion URLs or perform one bounded in-place re-window on an already-captured windowed URL if it surfaces uncovered section tokens. Validation and flagged states route to the blind judge (`gpt-6.3-astra`).
2. Render the finished pure Atticus reader standalone:
   ```bash
   python -m statute_ops.render_html \
     --summary-json <survey_output.json> \
     --output-html <survey_output.html> \
     --db <db>
   ```
   (Any remaining unresolved states render plainly marked.)
3. Report counts from `summarize_db` and link the JSON, Markdown summary, and standalone HTML reader.
4. **Optional post-judge diff:** Only after blind judging finishes, and only if the lawyer asks, compare against existing third-party 50-state charts to spot missing companion sections or statutory versus case-law splits. Keep third-party answers out of the evidence.
