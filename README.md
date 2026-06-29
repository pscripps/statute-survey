# statute-survey

A portable Claude skill for **multi-jurisdiction statutory surveys** — mapping one statute type
(public records, biometric privacy, wiretapping, etc.) across all 50 states + DC.

It's built around the part of 50-state research that's actually hard. A general deep-research pass,
seeded with an NCSL/IPP/RCFP-style survey, already gets the *citations* right. The pain is the **last
mile**: getting the real statutory text and confirming it *substantively supports* what you're citing
it for — because state legislature sites (and the free aggregators) block headless access in wildly
inconsistent ways. As one verification specialist put it: *"the intellectual checking is not the
difficult part — it's the plumbing to get the source."* This skill is the plumbing, plus a verifier.

## What it does
1. **Intake** (asks upfront): topic; whether the topic is universal (every state has one, e.g. public
   records) or patchwork (some have none, e.g. biometrics); your starting surveys; jurisdiction scope;
   output format.
2. **Retrieves official-source-first**, using a verified per-state source digest with citation→URL
   **fast-path patterns** where they exist, falling back to search → browser → trustworthy backup.
3. **Checks substantive support** per jurisdiction against the retrieved primary text — not just
   "does the section exist / does the string match."
4. **Outputs** a terse, action-first brief: surveys-relied-on + an unreachable-jurisdiction triage
   block on top, then a confidence-scored table with the exact consulted deep link per row.

## Install
Drop the `statute-survey/` folder into your Claude skills directory (e.g. `~/.claude/skills/`).
It's plain Markdown — on any AI platform without a skills loader, just open `SKILL.md` and follow it.
No API keys, no services to connect. The Claude-in-Chrome MCP is used *when present* for the
JS-rendered / blocked sites, but is not required.

## Files
- `SKILL.md` — the workflow (intake → retrieve → verify → output).
- `reference/state-code-sources.md` — **the backbone**: official code host + fast-path pattern +
  empirically-graded access note per state (see methodology below).
- `reference/confidence-rubric.md` — High/Medium/Low, grounded in the citation-hallucination taxonomy;
  substantive support is the top bar.
- `reference/claude-in-chrome.md` — how to use Claude-in-Chrome for the blocked / JS / Lexis states.
- `reference/chrome-extraction.md` — optional batch-extraction macro for a folder of pre-saved statutes.
- `examples/` — a worked run + the bundled public-records seed survey (50 states, with deep links).

## How the source digest was built (methodology)
- **Hosts + patterns** were derived from the live official deep links published in NCSL's *Public
  Records Law and State Legislatures* survey — so they're real, not guessed.
- **Access notes** come from a headless triage (2026-06-29): one known section per state was fetched
  with a browser user-agent and classified by what actually came back.
- **Fast-path patterns** for 9 states were verified end-to-end (built from a fresh cite → fetched →
  section text present): WA, MN, NE, AL, OH, MD, VA, ME, NC.

### 50-state + DC status (as of 2026-06-29)
- **headless-OK (~31):** plain fetch returns the text — no browser needed.
- **PDF (4):** IA, KY, ND, **WY** (WY = free official title-level PDFs on `wyoleg.gov`).
- **Chrome-required (10):** HI, ID, MI (blocked/timeout); IN, NJ, NM, SD, DC, PA-statutes, TX (JS apps).
- **No free *headless* path (4):** AR, GA, MS, TN — official routes to Lexis; reachable via Chrome
  (Lexis seat, or Justia/FindLaw rendered), then verify. **Not a copyright problem** — the text is
  public domain (*Georgia v. Public.Resource.Org*, 2020); it's platform/access lock-in.
- **search/stale (1):** IL (site mid-migration).
- **Free backups:** Public.Law (`{state}.public.law`, headless-OK) covers only CO, FL, NV, OR, TX —
  notably resolves **TX** and **CO**. Justia/FindLaw block headless (403). Public.Resource.Org
  (`law.resource.org`) is an archival mirror (may be dated). Chrome how-to in
  `reference/claude-in-chrome.md`.

## Important caveats
- **Access notes are snapshots, not verdicts.** Sites get rebuilt — today's triage already found 4
  states (MT, NV, UT, WV) that quietly got *easier* and TX that got *harder*. Re-test a difficult row
  before trusting it if it's older than ~6–12 months.
- **Derivability ≠ confidence.** A missing URL pattern means "you must search to find the link," a
  *speed* cost — not that the state is hard to verify or low-trust.
- **No legal interpretation.** This retrieves, verifies substantive support, and tabulates. It does
  not opine on meaning or enforceability.

## License
MIT — see `LICENSE`. Built on open legal data; share freely.
