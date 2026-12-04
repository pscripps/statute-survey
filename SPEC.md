# Statute Survey spec

## Words

- **Brief:** A locked research specification with topic, conduct scope, exclusions, universality (`universal` or `patchwork`), and required structured columns.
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

### Hard caps and single-state execution
Python enforces a 50-state cap and per-state timeouts. One runner owns the process lock. Within that runner, `--concurrency` accepts 1 through 5 states (default 1). Requests to each host are serialized and spaced, and each state checkpoints to SQLite.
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
