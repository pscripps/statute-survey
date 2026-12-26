# Statute Survey Failure-Mode Ledger

Permanent record of failure modes uncovered across earlier statutory-survey prototypes and live legislature fetch probes. Every deterministic gate, snapshot rule, and frozen regression fixture in this repository exists to prevent these failures from recurring.

## 1. Legislature Site & Retrieval Barriers

1. **HTTP 200 JavaScript SPA shells mistaken for statutory text:** `statutes.capitol.texas.gov/Docs/PE/htm/PE.16.htm` returns HTTP 200 with 1,354 chars of Angular navigation chrome (`has_1602=false`), and `alison.legislature.state.al.us/code-of-alabama?section=13A-11-31` returns a Next.js shell headless. Both render full official text in installed Chrome Playwright (22,268 chars for TX, 2,591 chars for AL). Python must detect JS shells and escalate inline to installed Chrome Playwright rather than passing chrome to an LLM.
2. **Lexis/CAPTCHA-gated official publishers (`advance.lexis.com`):** AR, GA, MS, and TN route official codes through Lexis (`GA` returns HTTP 200 with 0 chars headless and triggers `PawFirstDocAccess` CAPTCHA on document open). Unattended runs must never bypass CAPTCHAs or fabricate answers from search snippets; they must record `blocked_needs_browser` cleanly.
3. **Headless 403 / Cloudflare blocks on official HTML:** `nysenate.gov` (NY) and `capitol.hawaii.gov` (HI) return HTTP 403 to plain HTTP clients even with browser user-agents, while official alternate routes (`legislation.nysenate.gov/pdf/laws/PEN250.05` for NY) or installed Chrome Playwright succeed.
4. **PDF size extremes (too short vs. whole-title dumps):**
   - **False short-section rejection:** An earlier 300-char minimum rejected NY Penal Law § 250.05 (`legislation.nysenate.gov/pdf/laws/PEN250.05`), whose complete, valid codified text is 248 characters.
   - **Whole-title PDF dumps:** `wyoleg.gov/statutes/compress/title07.pdf` (694 KB, 724,699 chars) and `content.leg.colorado.gov` OLLS PDFs exceed LLM context windows and leave large files on disk unless sliced to the target sections and cleaned up in `finally`.
5. **Fragile reverse-engineered legislature APIs:** A hardcoded Alabama GraphQL query broke live with `Unknown argument "versions" on field "Query.codesOfAlabama"`, causing a 0-char `unusable_source` failure while installed Chrome Playwright loaded the official ALISON section page directly.
6. **Incomplete TLS chains and macOS Python 3.14 missing root bundle:** CT (`cga.ct.gov`) and VT (`legislature.vermont.gov`) serve incomplete TLS chains, and python.org macOS Python 3.14 fails HTTPS verification unless explicitly configured with `certifi.where()` (with `/etc/ssl/cert.pem` fallback and Playwright fallback).
7. **Undeclared `windows-1252` character encoding:** AK, NV, and OR serve `windows-1252` without charset headers; naive UTF-8 decoding corrupts curly apostrophes and section symbols (`§`), breaking verbatim-quote matching.
8. **Stale third-party aggregators and dead legacy URLs:** FindLaw GA missed the 2025 amendment (`Ga. L. 2025 SB 153`), FindLaw NJ missed the 2024 OPRA overhaul (`P.L. 2024 c.16`), and legacy hosts (`ilcs3.asp`, `public.leginfo.state.ny.us`) return 404/500. Official state legislature hosts are mandatory; backups never produce `found`.
9. **Rate-limit storms from parallel state fetching:** Running multiple states concurrently triggers HTTP 429s and timeouts on fragile legislature servers; serialize requests per host with a politeness delay. Run 1 to 5 states concurrently and allow one runner per database directory.

## 2. Non-Codified, Tangential & Multi-Section Hits

1. **Session laws and bill markup treated as codified law:** Pages containing enacting clauses (`Be it enacted by the Legislature`, `House Bill No.`, `Senate Bill No.`, amendment strike/underline markup) are not codified statutes and must be rejected pre-distillation as `unusable_source`.
2. **Soft-404 and navigation-chrome HTTP 200 pages:** Legislature sites frequently return HTTP 200 for "Section not found" banners or empty search templates. Deterministic usability checks must reject these before any model sees them.
3. **Tangential / off-topic statute substitution:** Researching wiretapping or ALPR often pulls adjacent sections in the same title (voyeurism, peeping, stalking, or general trespass/privacy sections) that do not govern the locked `conduct_scope`. The blind judge must reject these as `rejected_off_topic`.
4. **Wrong-code / wrong-section collisions:** Matching a section number without verifying the code name (Penal vs. Government Code) or chapter produces fabricated authority.
5. **Single-section tunnel vision on multi-section acts:** Statutory regimes routinely split definitions, core prohibitions/consent rules, exceptions, criminal penalties, and civil remedies across 3 to 5 sections (e.g., WA `RCW 9.73.030`, `9.73.060`, `9.73.080`; NY `Penal Law §§ 250.00, 250.05`). Capturing only 1 URL causes real remedies or penalties to be misreported as `not_in_section`. Stage 1 discovery and Stage 2 snapshot capture must support a bounded bundle of operative section URLs per state (up to 5).
6. **Right quote, wrong column (dimension-fit failure):** A real, verbatim quote from the right statute filed under a column whose question it does not answer (e.g., a definition filed under permitted-use or remedies) passes string-matching checks while corrupting the table.

## 3. Summary Drift, Orchestration & Verification Failures

1. **Overstating statutory exceptions in summaries:** In an earlier smoke run, WA `RCW 9.73.030(2)` failed grounding because the overview generalized one-party recording exceptions beyond the statute's text (omitting that the threat exception specifies extortion, blackmail, or bodily harm).
2. **Brittle deterministic word-cap rejections:** In an earlier smoke run, MA failed solely because one column finding was 46 words against a 45-word hard cap, even though the legal extraction was accurate. Word limits should enforce reasonable bounds without failing valid 1-word overruns, while keeping summaries tight and uniform.
3. **Civics framing and ungrounded speculation:** Earlier runs padded findings with policy preambles ("Open government keeps a democracy accountable") or speculated about unretrieved laws ("a general privacy law may apply"). Distillation must state only operative rules present in the captured snapshots (`retrieved-or-silent`).
4. **Hardcoded URLs hiding broken discovery:** Earlier smoke tests hardcoded official URLs for WA, MA, NY, and AL, never proving live citation discovery end-to-end.
5. **Ephemeral text instead of persisted real snapshots:** Earlier prototypes discarded fetched text after each run and never saved structured snapshots (HTTP metadata, final URL, fetch tier, SHA-256, cleaned text, HTML/PDF provenance) to disk for audit and blind-judge replay.
6. **Unpinned models and freehand JSON parsing:** Running `codex exec` without a pinned model or `--output-schema` forced regex fence-stripping. Every LLM call must use `-s read-only --ephemeral --ignore-user-config --output-schema` with a pinned model.
7. **Conflating absence, technical blocks, and unusable sources:** `confirmed_absence` (two documented negative official searches), `blocked_needs_browser` (Lexis/CAPTCHA/403 after browser retry), `site_unreachable` (only connection or HTTP 5xx failures), and `unusable_source` (bill markup, JS shell, soft-404) are distinct statuses and must never be merged.
8. **Post-hoc regex categorization over prose:** Regex-parsing prose findings into display buckets with a default arm caused silent drift. Canonical bucket values must be schema-locked at distillation time and validated deterministically.
9. **Prototype smoke failures motivating the reset (0/5):** Earlier 5-state wiretapping smoke runs produced 2 `unusable_source` (AL GraphQL error, NY <300 chars), 1 `blocked` (GA Lexis), and 2 `failed` (MA 46>45 words, WA overstated overview), confirming that a first-principles Python-owned pipeline was required.

## 4. Mandatory Frozen Regression Cases

Every validator, usability gate, and blind-judge change must pass frozen offline fixtures covering at least these cases before running live:

- **Reject at intake:** `"research wiretapping"` (vague), `"what do the states say about negligence?"` (broad common-law), `"does Washington have a privacy law?"` (single-state).
- **Accept at intake:** Structured multi-state brief with conduct scope, exclusions, universality, and locked columns.
- **Reject as `unusable_source`:** TX Angular SPA shell (HTTP 200, 1,354 chars, no section text); session-law bill markup (`Be it enacted by the Legislature` or a single marked-up word such as `may <del>not</del> intercept`); soft-404 ("Section not found" on HTTP 200).
- **Retry and resume:** Failed captures feed their URLs and reasons into the second discovery call. A missing or altered snapshot invalidates its found checkpoint, even when resume stops in an earlier state.
- **Accept short real statute:** NY Penal Law § 250.05 (248 chars, valid codified text extracted from official PDF).
- **Accept sliced title PDF + cleanup:** Large title PDF (WY-style) sliced to operative section with temporary PDF deleted in `finally`.
- **Reject as `blocked_needs_browser`:** GA Lexis empty shell / CAPTCHA gate (must never be marked `found` from search snippets).
- **Reject as `rejected_off_topic`:** Voyeurism or peeping statute returned for a wiretapping conduct scope.
- **Reject at deterministic verifier:** Unfetched `source_url`, missing `verbatim_quote`, non-verbatim quote mismatch, invalid enum bucket, or missing required column.
- **Reject at blind judge:** Overstated exception (WA `RCW 9.73.030(2)` drift) or right quote placed in wrong column (dimension-fit mismatch).
- **Enforce hard caps:** Refuse more than 50 states, more than 5 concurrent workers and competing processes in one database directory.

Run offline cases with `python3 -m unittest discover -s tests`. The PDF case exercises the installed extractor. Browser responses and judge verdicts are fixtures.

## 5. Newly Observed Edge Cases (5-State Wiretapping Live Proof, 2026-11-28)

1. **NY OpenLegislation PDF URL shape (`PEN250.05` vs `PEN`):** Discovery attempt 1 returned `legislation.nysenate.gov/pdf/laws/PEN` (a 5,506-char TOC without section text) instead of per-section `legislation.nysenate.gov/pdf/laws/PEN250.00` and `PEN250.05`. Attempt 2 fell back to `www.nysenate.gov/legislation/laws/PEN/250.00`, which returned HTTP 403 (`bot-block`) in both HTTP and headless Chrome. Discovery guidance for NY must explicitly show the concatenated `{LAW_CODE}{SECTION}` PDF pattern (`PEN250.05`).
2. **ALISON partial DOM render before section body loads (`AL`):** Installed Chrome Playwright defeated Alabama's Next.js shell, but `13A-11-30` (Definitions) satisfied the usability gate once its heading appeared (`Section 13A-11-30 Definitions.`) before the definitions body finished hydrating. The isolated blind judge caught the missing definitions text and rejected the row instead of letting an ungrounded summary pass.
3. **Strict verbatim-quote formatting mismatches (`WA`, `TX`):** Both WA (3 official RCW snapshots) and TX (3 official `tcss.legis.texas.gov` snapshots) were discovered and captured cleanly, but distillation failed deterministic validation on `quote differs from source` (3 columns each), indicating the model introduced minor quote edits/ellipses that needed tighter contiguous-substring prompting and a targeted quote-extraction check.

## 6. Hard-State Non-Browser Attempt History (September 2026 Probes)

Mined from 14 dated September 2026 non-browser probe logs:

1. **Truncated HTTP 200 downloads (`CO`):** `olls.info` title 24 HTML ended with connection reset after 21.7 MB despite HTTP 200; verify complete transfer rather than trusting status 200 alone.
2. **NXT XML node-count truncation (`NJ`):** Default NXT navigation caps at 200 nodes and silently truncates Title 12A before target sections; requires raising `maxnodes` (e.g., 2000) before treating a citation as absent.
3. **PDF served from `.aspx` URLs (`KY`):** `apps.legislature.ky.gov/law/statutes/statute.aspx` returns PDF bytes rather than HTML; always detect PDFs by magic bytes/`Content-Type`, not URL extension.
4. **Navigation-table HTTP 200 pages (`ND`):** `ndlegis.gov` chapter HTML pages return HTTP 200 link tables without section bodies; use the documented complete-code JSON endpoint or PDFs.
5. **Host split between Cloudflare-blocked and static (`HI`):** `www.capitol.hawaii.gov` is Cloudflare-blocked, while `data.capitol.hawaii.gov/HRS{chapter}/` serves static section HTML and directory mod-dates.
6. **Unauthenticated API 401s & non-consolidated summaries (`GA`, `NY`, `AR`, `MS`):** GA `/general-statutes` API and NY OpenLegislation JSON API return HTTP 401 without keys; GA legislative summaries and AR/MS bill HTML are amendments, not consolidated code. NY per-section PDFs (`legislation.nysenate.gov/pdf/laws/{documentId}`) work without an API key.
7. **Advertised XML 404s (`IA`):** `legis.iowa.gov` 2024 slim XML links returned 404 while the corresponding 2024 PDFs succeeded.
8. **Transport timeouts are not absence (`MS`):** 45-second timeouts with 0 bytes on `MS` Ethics Commission pages are transport failures, never evidence of statutory absence.

## 7. 10-State Gnarly-Host Calibration Findings (2026-11-29)

Batch: `HI, NJ, NM, CO, WY, IL, LA, KY, ND, CA` (wiretapping, `gpt-6-luna`). Result: **3 `found` (KY, ND, WY), 5 `failed_validation` (CO, HI, IL, LA, NJ — all 5 retrieved real official text), 1 `blocked_needs_browser` (CA), 1 `unusable_source` (NM)**.

1. **CA `leginfo.legislature.ca.gov` returned HTTP 403 during calibration to both HTTP and headless Chrome:** Previously `headless-OK`, now bot-blocked across all 3 Penal Code URLs (`632.`, `632.7.`, `637.2.`). Needs visible Chrome / Pass 2 browser or verified alternate official route.
2. **NM `nmonesource.com` opaque Qweri chunk URLs not discoverable by plain web search:** Discovery returned zero official URLs for `nmonesource.com`; requires either Qweri index lookup or browser navigation.
3. **Generic retrieval stack succeeded on 8/10 gnarly states without custom scrapers:** KY `.aspx` PDFs, ND chapter PDFs, WY NXT HTML, CO OLLS HTML, HI `data.capitol.hawaii.gov`, IL via inline Chrome Playwright fallback, LA opaque `?d=` URLs, and NJ NXT HTML all captured real official text automatically.

## 8. Split-Regime / Separate-Chapter Omission (50-State Wiretapping Pass 1, 2026-12-04)

1. **Civil vs. criminal statutory splits missed by single-pass discovery (`CT`, `AL`, `KY`, `MT`, `ND`, `SD`, `VT`):** Many states split a single legal regime across separate titles or chapters (for example, Connecticut's civil eavesdropping remedy in `Conn. Gen. Stat. § 52-570d` vs. its criminal wiretap offense in `§§ 53a-187` to `53a-189`, or Alabama's `Title 13A` criminal eavesdropping vs. `Title 20, Ch. 2B` wiretapping). Because the blind judge only inspects snapshots Python actually captured, a row that grabs only one half of a split regime passes all gates with `not_in_section` on the missing half.
2. **Check split chapters independently.** After validation, search once for companion sections on official domains and repair malformed discovery URLs. The blind judge can assess only the statutory text captured.
3. **Wrong target versus blocked access.** Rendering the same missing section in Chrome recovered none of eight historical attempts. Seek a different official URL. On gated publishers, retain hints and let the operator handle the challenge once.


## 9. Classification boundaries

1. A narrow exception can look like a second baseline rule. Resolve the lawyer’s ordinary scenario before classifying splits by medium or by civil and criminal regime.
2. A statute limited to government interception cannot establish a private recording rule. Keep an off-topic capture separate from two independent official searches documenting absence.
