---
name: statute-survey
description: >-
  Run a multi-jurisdiction survey of one statute type (e.g. public records, biometrics,
  wiretapping). Retrieves statutory text official-source-first, checks whether each source
  substantively supports the cited proposition, and outputs an unreachable-jurisdiction
  triage block plus a confidence-scored results table with prominent source provenance.
  Optionally emits a markdown brief for the html-explainer skill.
user-invocable: true
allowed-tools: Read, Write, Edit, WebSearch, WebFetch, AskUserQuestion
---

# statute-survey

You are running a multi-jurisdiction statutory survey. The user already knows how to find
citations (NCSL/IPP/RCFP-style 50-state surveys get those right). Your job is the part that
is actually hard: **get the real statutory text and confirm it substantively supports what the
user is citing it for**, jurisdiction by jurisdiction, then present it terse and action-first.

The bottleneck is plumbing, not reasoning — official legislature sites and even free aggregators
block headless access. So retrieval is official-source-first, falls back to a real browser, and
records what it learns so the next run is faster.

## When this skill applies
- The user wants the same statute type mapped across many U.S. jurisdictions.
- They have (or can get) a starting survey that supplies candidate citations.

## When this skill does NOT apply
- A single-jurisdiction question (just retrieve and read directly).
- Free-standing case-law research (use CourtListener-based tools). This skill is statutes-first: even
  in coding mode it does not research case law as a product — it *surfaces* a flagged/known
  statute-vs-case-law divergence for a decision (sourced or UNVERIFIED), never opines on it.
- Anything asking for a legal *opinion* or enforceability call. Retrieve-only mode retrieves,
  verifies, and tabulates. Interpret-and-code mode assigns a category *from the statutory text* and
  *surfaces* the genuine judgment calls — it still does not opine on meaning or enforceability.

## Inputs (ask upfront with AskUserQuestion — judgment, not a survey)
1. **Topic** — what statute type? (e.g. public records, biometric privacy, wiretapping)
2. **Mode** — *retrieve-only* (map, verify, tabulate — the default) or *interpret-and-code* (assign
   each jurisdiction a category per dimension, e.g. one-party vs all-party consent)? Coding loads
   [`reference/coding-surveys.md`](reference/coding-surveys.md) and applies its done-gates + decision
   format; retrieve-only skips all of that.
3. **Universality** — does every jurisdiction have one (UNIVERSAL, e.g. public records) or do
   some genuinely have none (PATCHWORK, e.g. biometrics, state health-privacy)? This governs how
   a blank is read: for universal topics a blank is a gap to chase; for patchwork it may be a real
   confirmed absence.
4. **Starting sources** — which surveys do you have? Options: *I'll paste them* / *go find
   authoritative ones for this domain* / *I have some, search anyway*.
5. **Scope** — `50 + DC` (default) / `50 only` / `maximally inclusive (50 + DC + territories)`.
6. **Output** — live table here / markdown file / both. (Ask now; follow-ups often precede
   committing to a file.)
7. **Dimension registry (coded surveys only)** - the closed set of dimensions, each carrying the
   one-line question it answers (categories where fixed). None exists -> author it now and get it
   ratified before any cell is coded; then instantiate the standard project layout
   ([`reference/project-structure.md`](reference/project-structure.md)) before retrieval starts.
   A new dimension mid-run is a registry change, never an inline invention.

## Workflow
*End-to-end map with every artifact and its check:
[`reference/entry-lifecycle.md`](reference/entry-lifecycle.md) — read it before a coded survey.*
1. **Seed & cite-extract.** Ingest the provided surveys (or run a scoped WebSearch for authoritative
   ones for this topic — e.g. the RCFP Open Government Guide for public records). Extract the
   candidate citation per jurisdiction. Record the *set* of surveys consulted; these are rendered
   ONCE at the front of the output as "Surveys relied on" — never repeated per row.
2. **Retrieve, official-first.** For each jurisdiction, look it up in
   [`reference/state-code-sources.md`](reference/state-code-sources.md). That digest gives a verified
   official host and, for many states, a citation→URL **pattern**. Retrieval order:
   - **Chrome pre-flight (hard gate):** if scope includes any `Chrome-required`/`Lexis-routed`
     state, verify the Chrome MCP responds (one tabs-context call) BEFORE starting. Down → STOP and
     ask; proceeding without it is the user's explicit choice, and every affected state becomes
     `unknown (not retrieved)` in triage. Never proceed silently.
   - **Consult the fetch log; never repeat a failure.** Where the project keeps a retrieval log
     (regime-atlas: `logs/fetch-log.jsonl` — scripts log automatically; log Chrome dead-ends via
     `scripts/fetchlog.py`), read the digest rows for in-scope states plus the log tail at run
     start, and check the log before each attempt. A (state, url, method) tuple that failed this
     run is dead — move to the next fallback tier. Cross-run retries only via the digest's re-test rule.
   - **Fast-path:** if a pattern exists, build the section URL from the cite and WebFetch it. This
     skips a search. But a pattern is a **hint, not a guarantee** — if it 404s, returns empty, or the
     page isn't the cited section, abandon it (and note the failure so the digest can be demoted).
   - **Fallbacks, in order:** (a) site search on the official host; (b) Claude-in-Chrome MCP (a real
     browser defeats `403`/JS-gate blocks — use directly for `Chrome-required` and `Lexis-routed` rows;
     see [`reference/claude-in-chrome.md`](reference/claude-in-chrome.md) for the how-to); (c) a
     trustworthy backup (Public.Law where covered, Justia/Cornell LII) — BACKUP only, never the sole cite.
   - Only a URL a retrieval **actually succeeded on** may be recorded as the consulted deep link.
   - **PDF sources:** never hand-parse PDF bytes or write a parser — use the project's fetch tooling
     (`fetch-snapshot.py --pdf`) or `pdftotext` directly; Chrome as last resort.
   - **Codified text only:** never capture or code from a session law / bill (amendment markups,
     enacting clauses). The fetch tooling refuses marker text; an enacted-not-yet-codified act is a
     flagged gap with its effective date, never a coded value.
   - For PATCHWORK topics, a diligent negative search → mark **confirmed absence**.
3. **Substantive-support check.** Per jurisdiction, against the retrieved primary text, answer the
   real question: *does this section actually support the proposition we're citing it for?* — not
   merely "does the section exist" or "does the text string match." Watch for the insidious failure
   modes in [`reference/confidence-rubric.md`](reference/confidence-rubric.md) (right cite but the
   section supports something narrower/different; misleading paraphrase). Run this per-jurisdiction
   and independently — check against the text, never model-vs-model.
4. **Score** each jurisdiction High / Medium / Low per the rubric; every non-High row states its reason.
5. **Residual triage.** Jurisdictions still unreachable for technical/blocking reasons go to the
   top-of-output triage block (distinct from confirmed absence).
6. **Emit** per the chosen output. Draft every reader-facing word per
   [`reference/copy-standards.md`](reference/copy-standards.md) — voice routing, canonical
   phrasings, absence vocabulary, and the hard bans live there. If markdown, shape it for
   html-explainer (see below).
7. **Digest rollup (done-gate).** Distill the run's fetch-log outcomes into the digest: promote or
   demote access notes, update patterns and last-verified for every site touched. The run is not
   done until the digest reflects what the run learned.

## When the survey codes/interprets (interpret-and-code mode)
Some surveys go past mapping and assign each jurisdiction a **category per dimension** (e.g. one-party
vs all-party consent). That crosses into interpretation and needs structure the retrieve-only core
lacks: coding every value against a verbatim quote, knowing when coding is *done*, and surfacing the
judgment calls compactly instead of as prose at the end. Three done-gates say a phase finished —
**containment** (every value backed by a verbatim quote from the retrieved text), **dimension fit**
(the quote answers the dimension's registry question, not merely present near the topic), and
**coverage** (every required dimension filled or an explicit unknown). Genuine calls go in a front-loaded
**Decisions needed (N)** block, each in plain language with every fact — statute text and case law —
carrying a real link or a UNVERIFIED flag. Full spec, triage triggers, and the decision format:
[`reference/coding-surveys.md`](reference/coding-surveys.md).

## Output (terse, action-first — this is activity to be acted on)
*Interpret-and-code mode prepends a front-loaded **Decisions needed (N)** block above everything below
— see [`reference/coding-surveys.md`](reference/coding-surveys.md).*

**1. Surveys relied on** — listed once, name + link.

**2. Unreachable (N)** — count up top, then one line each: `ST · consulted link · one-line reason`.

**3. Results table** — alphabetical by 2-letter abbreviation:

| ST | Outcome | Source tier | Consulted deep link | Exact citation | Confidence | Notes |
|----|---------|-------------|---------------------|----------------|------------|-------|

- **Outcome**: `has` / `none` (confirmed absence) / `unknown` (also in triage block).
- **Source tier**: `official` or `backup`.
- **Consulted deep link**: the exact statute-section URL actually retrieved — not a survey, not a homepage.
- **Confidence**: `High` / `Medium (reason)` / `Low (reason)`.

## Frontend handoff
**The frontend is a form to fill, not a thing to design.** When the target is a template-driven
pipeline (regime-atlas), never generate or hand-edit HTML/JS: the mutable surfaces are the regime
data JSON - entered only through the project's emission script (regime-atlas:
`scripts/make-cells.py`, which refuses unverbatim quotes), never authored directly - the registry
entry, and the doctrine file — then run the project's build. Templates are hash-pinned; the build
fails if they were touched. Structural change is limited to what the data dictates (tile counts,
column names — via the registry, never the markup). Display buckets are a registry-defined
mapping emitted by the build - never a separate categorization script over prose. Project layout
standard: [`reference/project-structure.md`](reference/project-structure.md).

**html-explainer (optional side feature).** When output = markdown, write a file with: YAML
frontmatter (`title`, `topic`, `scope`, `date`, `audience`); an executive summary; a methodology
section naming which surveys seeded it; the comparison table; per-jurisdiction `h3` sections; and a
source registry with full inline URLs. Tag Low/Medium rows `[LOW-CONFIDENCE: reason]`.
html-explainer *grounds in* this file (it is not a markdown→HTML converter) — the user invokes
html-explainer separately and points it at the brief.

## Edge cases
- **Confirmed absence vs unreachable** are different and must not be conflated. Absence requires a
  clean negative search and is only valid for PATCHWORK topics.
- **Overlapping / related sub-statutes** (a main act plus scattered related sections): capture the
  primary cite in the row, list related sections in Notes.
- **Headless-hostile sites** (pre-flagged in the digest): go straight to Chrome; if Chrome isn't
  connected, record a clean Unreachable entry rather than guessing.
- **Westlaw**: only as an opt-in fallback for the residual. See
  [`reference/chrome-extraction.md`](reference/chrome-extraction.md) and its TOS note.

## What this skill does not do
- No free-standing legal opinions or enforceability calls. Coding mode assigns categories from the
  text and *surfaces* judgment calls; it never decides the hard call for you.
- No case-law research as a product (statutes-first). A flagged/known statute-vs-case-law divergence
  is surfaced with a real source link or marked UNVERIFIED — never asserted on the model's word.
- No reliance on a backup/aggregator as the sole source for a High-confidence row.
- No fabricated URLs or citations — if a source can't be reached, say so (Unreachable), don't invent.
