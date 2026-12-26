# Statute Survey spec

The survey uses codified statutes from official state legislature sites only. It does no case-law checking. Lexis PAW portals and New Mexico’s `nmonesource.com` remain official sources. When automated retrieval is blocked, use a browser or Skydive and leave any CAPTCHA to the operator.

## Words

- **Capture brief:** A locked Stage-1 retrieval specification (`CaptureBrief`) with `prompt`, `topic`, `conduct_scope`, optional `actor` and `lawyer_objective`, `exclusions`, and `universality` (`universal` or `patchwork`), without premature columns or map buckets.
- **Brief:** A locked research specification (`ResearchBrief`, inheriting `CaptureBrief`) adding required structured `columns` and optional `map_column`.
- **Captured:** A state row anchored to a verified official operative bundle saved during `--capture-only`, ready for corpus alignment and later distillation without re-fetching.
- **Snapshot:** A real official-text capture saved on disk by Python from HTTP, PDF extraction, or installed Chrome Playwright, recording requested/final URL, HTTP status, fetch tier, SHA-256, and cleaned statutory text.
- **Operative bundle:** The 1 to 5 official snapshots captured for one state covering the statutory sections needed to answer all locked columns (definitions, core rule, exceptions, penalties, remedies).
- **Found:** A state row anchored to a verified official operative bundle that passes both deterministic validation and isolated blind-judge verification.
- **Blocked:** A state whose official publisher requires interactive browser/CAPTCHA access (`blocked_needs_browser`), distinct from confirmed statutory absence.
- **Site unreachable:** All candidate captures failed with connection errors or HTTP 5xx responses. Recheck the state later.
- **Unusable source:** No usable official text was found, for example because discovery returned no candidates or a page contained a JS shell, missing section, or non-codified bill.

## Pipeline Contract

### Intake gate
The pipeline rejects vague, broad common-law, or single-state prompts before any network or model call and locks a structured Brief for valid multi-state prompts.
1. `"research wiretapping"` -> rejected with guidance asking for conduct scope and differentiating columns.
2. `"what do the states say about negligence?"` -> rejected as a broad common-law subject not anchored to a discrete multi-state statute.
3. `"does Washington have a privacy law?"` -> rejected as a single-state query.

### Hard caps and concurrent execution
Python enforces a 50-state cap and per-state timeouts. Each runner holds a lock keyed by the resolved database directory. Independent directories can run concurrently. Within that runner, `--concurrency` accepts 1 through 5 states (default 1). Requests to each host are serialized and spaced, and each state checkpoints to SQLite.
1. A run requesting 51 states -> refused before any network call or database write.
2. Two runner processes targeting the same database directory -> second process exits immediately with a concurrency lock error.

### Official-text snapshot capture and usability gate
Python fetches official state legislature URLs via HTTP, PDF extraction (deleting temp PDFs), or inline installed Chrome Playwright, rejecting JS shells, soft-404s, CAPTCHAs, and bill markup before any LLM sees the text.
1. Official URL returns a JS SPA shell or HTTP 403 -> Python escalates inline to installed Chrome Playwright and saves the rendered official snapshot.
2. Official PDF returns a short complete statute (248 chars, NY Penal Law § 250.05) -> accepted as usable codified text; raw temp PDF is deleted.
3. Official page returns bill markup (`Be it enacted by the Legislature`) or Lexis CAPTCHA -> rejected as `unusable_source` or `blocked_needs_browser` before distillation.

For Pass 2, use `--rerun` to revisit checkpointed states. `--visible-browser` opens visible Chrome for unattended fallback and stops at a CAPTCHA. `--interactive-captcha` works with `--concurrency`. One interactive Chrome session uses the terminal at a time while automated states continue. Complete the challenge or navigate to the target section in the open tab and press Enter, or type `skip` to keep the state blocked. Human captures go through the same official-URL, text, distillation, and blind-judge checks.

### Schema-locked distillation and blind judge
Schema-locked Codex CLI calls distill uniform structured rows strictly from saved official snapshots, and an isolated blind judge verifies every citation, verbatim quote, conduct-scope fit, and column claim before marking a state `found`.
1. Distilled row cites an unfetched URL, misses a required column, or has a non-verbatim quote -> deterministic validator rejects the row.
2. Distilled row cites an adjacent off-topic statute (voyeurism for wiretapping) or overstates statutory exceptions -> blind judge rejects the row (`rejected_off_topic` or `failed_judge`).
3. Valid official operative bundle passes deterministic checks and blind-judge verification -> persisted as `found` in SQLite and exported to a deterministic JSON summary.


### Scope and evidence

Each column can set `core` (default false), `baseline_rule` (default null), `boundary_examples` (default empty) and `require_in_section` (default false). Wiretapping marks consent, criminal penalty and civil remedy as core. Consent describes ordinary private recording by a participant. Officer-directed exceptions and offense grading do not set the consent label.

Preserve HTML block boundaries and use registry encoding before response charset. Treat ISO-8859-1 as Windows-1252. Slice large documents at section headings, merging neighboring windows under the text cap. Keep window matches and misses in memory. A missing expected section alone does not trigger automatic browser escalation. Retry a destroyed browser execution context once after DOM load. An approved gated visit uses saved citation hints and one entry attempt without discovery. Never automate a challenge.

Validate every distinct cited section and both endpoints of ranges against the official bundle. Reject prose admitting omitted operative text and cited targets that windowing missed unless another capture covers them. For universal surveys, a missing required rule triggers the single companion search first. If it adds text, the flagged model extracts again. Otherwise validation fails. Other validation errors or skipped search allow one flagged repair. Never infer absence from missing evidence. Require two clean official searches with no candidate URLs and documented findings. Both `universal` and `patchwork` surveys require distinct accounts with checked official URLs and why no statute applies.

### Completeness and review

Allow two discovery calls, six candidate fetches and five usable snapshots per state. By default, one bounded search call per validated state checks the state's official domains for missing companion sections in split chapters and repairs malformed discovery URLs. If the bundle grows, Python extracts and validates the row once more. Every search call must record a completed search event. Do not retry the completeness call. Fetch only new registry-approved URLs. Log section numbers missing from the captured text in the attempt history. `--skip-completeness` skips only this search.

For each validated candidate, call one blind judge with expanded column enums. Where `allow_other` is true, include `other` and `not_in_section`. Send rows with newly captured companion sections or core values of `mixed`, `other` or `not_in_section` directly to `--flagged-judge-model` with `--flagged-judge-effort` (default low). All others use `--judge-model`. Off-topic rejection ends review. For other judge failures, the flagged model repairs the row once. Validate it again before one final flagged review.

### Persistence and reporting

Keep four SQLite tables. Add nullable `wall_elapsed_s` and `sum_state_elapsed_s` to `runs` and `content_sha256` to `snapshots` on opening an older database. Hash whitespace-normalized text separately from the full timestamped snapshot. Verify disk integrity once per found bundle at startup and independently at export. Legacy captures retain their original hashes. Reused results reference the original snapshot digests across runs.

`--capture-only` runs Stages 1–2 retrieval only, checkpointing `captured`, `confirmed_absence`, or unresolved states and surfacing any CAPTCHA/unresolved states immediately. A later full `ResearchBrief` run reuses verified `captured` disk bundles without re-fetching during initial preparation while keeping completeness search active (allowing new companion URLs or one bounded in-place re-window on an already-captured windowed URL when completeness surfaces uncovered section tokens). `--rerun` reuses verified disk evidence. `--refresh` takes precedence and fetches known URLs. Reuse an approved answer only for identical content, destinations and brief with sufficient review. Otherwise repeat extraction and review. On failed refresh, keep the prior bundle, mark `stale_unreachable` and exclude the state from current found results. Render the finished HTML reader standalone with `python -m statute_ops.render_html`.

Report wall and summed state seconds for the latest run only. Record stage timings, models, effort, search events and call counts, cache status and retry class in each row and its metrics attempt. Timeout and outage retries are `transient_retryable`. Other failures are `correlated_structural`. Successful results use `none`.
