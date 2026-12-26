# statute-survey

A statutory research pipeline that maps one legal topic across U.S. states and verifies every finding against captured official state legislature text.

The survey uses codified statutes from official state legislature sites only. It does no case-law checking. Lexis PAW portals and New Mexico’s `nmonesource.com` remain official sources. When automated retrieval is blocked, use a browser or Skydive and leave any CAPTCHA to the operator.

State legislature websites break standard web scrapers and research agents in inconsistent ways: HTTP 200 JavaScript shells, Lexis CAPTCHA gates, incomplete TLS chains, undeclared `windows-1252` encoding, whole-title PDFs, and adjacent off-topic statutes. In `statute-survey`, Python owns all network fetches, on-disk snapshots, SQLite state, hard caps, and deterministic validation. An isolated LLM (`codex` CLI) handles citation discovery, schema-locked extraction, and blind verification against the captured text.

## How it works

1. **Intake gate:** Rejects vague, single-state, or broad common-law prompts before any network or model call. Locks a structured brief with `conduct_scope`, `exclusions`, `universality`, and required columns.
2. **Official-text capture:** Fetches official legislature URLs (guided by [sources.json](sources.json)) via HTTP, `pdftotext` extraction, or local Chrome Playwright fallback. Saves cleaned text and SHA-256 metadata to disk, and rejects JS shells, soft-404s, CAPTCHAs, and session-law bills before any model sees them.
3. **Schema-locked distillation:** Extracts structured column values, findings, and verbatim quotes strictly from the saved operative bundle (up to 5 official sections per state).
4. **Evidence checks.** Python checks every cited section and range endpoint, each source URL and each quote. It rejects findings that admit the operative text is missing.
5. **Statutory completeness.** By default, one bounded search call per validated state checks the state's official domains for missing companion sections in split chapters and repairs malformed discovery URLs. If the bundle grows, Python extracts and validates the row once more.
6. **Blind review.** The judge sees the locked brief, statutory row and official text. Off-topic findings stop there. For other rejections, the flagged model makes one repair. Python validates the revision before a final blind review.

## Sample output

The historical example predates the completeness check. See [examples/wiretapping-sample.json](examples/wiretapping-sample.json) for a 5-state wiretapping run (`AL`, `GA`, `NY`, `TX`, `WA`). It shows all three outcomes from the verification pipeline:

- **3 `found` states (`AL`, `NY`, `WA`):** Verified official citations, `operative_section_urls`, structured column values, and verbatim statutory quotes.
- **1 `blocked_needs_browser` (`GA`):** Official Lexis publisher gated by CAPTCHA, recorded cleanly instead of falling back to stale aggregators or search snippets.
- **1 `failed_judge` (`TX`):** Rejected by the blind judge rather than silently accepted.

## Setup and usage

Requires Python 3.12+, Poppler (`pdftotext`), Google Chrome (for Playwright fallback on JS-rendered state codes), and the Codex CLI.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Run a survey with the built-in wiretapping preset (supports `--concurrency 1..5` across hosts, `--visible-browser` for headless-blocking sites, and `STATUTE_OPS_MODEL` to override the default Codex model):

```bash
python -m statute_ops.runner \
  --topic-preset wiretapping \
  --states WA,TX,NY,AL,GA \
  --db data/proof-wiretapping.db \
  --snapshots-dir data/snapshots/wiretapping \
  --output-json data/runs/wiretapping/survey_output.json \
  --concurrency 3 \
  --visible-browser
```

To build the standalone HTML reader from a saved export, run:

```sh
python -m statute_ops.render_html --summary-json survey_output.json --output-html report.html --db run.db
```

For exports with snapshot IDs, `--snapshots-dir` can replace `--db`. With neither source, the reader shows the exported quotes without surrounding text. The reader includes the full cleaned captures, so keep it with the private run files.

Every run also writes the JSON dataset (`survey_output.json`) and a companion Markdown summary (`survey_output.md`) with hyperlinked official citations, per-state timing, and a grouped triage queue (separating `blocked_needs_browser`, `site_unreachable` transitory outages, `failed_validation`, `failed_judge`, and `unusable_source`).

## Rechecking states

Use the same database and brief to resume. The runner skips completed states and checks the integrity of found rows before resuming. Only one process can write in a database directory at a time.

- `--capture-only` accepts either a `CaptureBrief` (no columns) or a `ResearchBrief` and runs official-text capture only, checkpointing `captured`, `confirmed_absence`, or unresolved states and immediately surfacing any CAPTCHA or unresolved states. A subsequent full `ResearchBrief` run automatically reuses verified `captured` disk bundles without re-fetching while keeping completeness search active.
- `--rerun` reviews verified disk captures again. It skips initial discovery and retrieval when usable evidence exists. The completeness check can still add new official sources.
- `--refresh` revisits known official URLs. It takes precedence over `--rerun`. When normalized text, destinations and brief match an approved row, Python reuses the answer without model calls. If the prior run skipped completeness, a default refresh performs it. A failed refresh retains the old evidence and marks it `stale_unreachable`.
- `--skip-completeness` skips only the companion search. New findings still require validation and blind review.
- `--judge-model` overrides `STATUTE_OPS_JUDGE_MODEL` (default `gpt-6.3-astra`). `--flagged-judge-model` overrides `STATUTE_OPS_FLAGGED_JUDGE_MODEL` (default `gpt-6.3-astra`). `--flagged-judge-effort` defaults to `low`. The flagged judge reviews rows when the search adds sections or a core value is `mixed`, `other` or `not_in_section`. The baseline judge reviews all other rows.
- `--interactive-captcha` requires explicit operator approval. The operator handles challenges. Unattended runs put AR, GA, MS, TN and NM in the browser queue without discovery.

The report separates wall-clock seconds from the sum of state durations for the latest invocation. Rows can include earlier checkpoints. Each row includes the cache status and retry class.

Run the offline checks:

```bash
python -m unittest discover -s tests
.venv/bin/ruff check statute_ops tests
```

## Repository layout

- `statute_ops/`: Core Python package (`intake.py`, `sources.py`, `snapshot.py`, `codex_client.py`, `validate.py`, `db.py`, `report.py`, `runner.py`, `deadline.py`).
- `sources.json`: 50-state official legislature host registry, fetch tiers, and encoding/access notes.
- `SKILL.md`: AI agent skill entrypoint for running `statute_ops`.
- `SPEC.md`: Behavioral contract and pipeline requirements.
- `FAILURES.md`: Regression ledger of legislature-site barriers and extraction failure modes.
- `examples/`: Exported sample output (`wiretapping-sample.json`) and reference seed surveys.
- `tests/`: Offline unit and regression tests with frozen HTML/text fixtures.

## License

MIT. See [LICENSE](LICENSE).
