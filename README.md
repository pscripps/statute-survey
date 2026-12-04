# statute-survey

A statutory research pipeline that maps one legal topic across U.S. states and verifies every finding against captured official state legislature text.

State legislature websites break standard web scrapers and research agents in inconsistent ways: HTTP 200 JavaScript shells, Lexis CAPTCHA gates, incomplete TLS chains, undeclared `windows-1252` encoding, whole-title PDFs, and adjacent off-topic statutes. In `statute-survey`, Python owns all network fetches, on-disk snapshots, SQLite state, hard caps, and deterministic validation. An isolated LLM (`codex` CLI) handles citation discovery, schema-locked extraction, and blind verification against the captured text.

## How it works

1. **Intake gate:** Rejects vague, single-state, or broad common-law prompts before any network or model call. Locks a structured brief with `conduct_scope`, `exclusions`, `universality`, and required columns.
2. **Official-text capture:** Fetches official legislature URLs (guided by [sources.json](sources.json)) via HTTP, `pdftotext` extraction, or local Chrome Playwright fallback. Saves cleaned text and SHA-256 metadata to disk, and rejects JS shells, soft-404s, CAPTCHAs, and session-law bills before any model sees them.
3. **Schema-locked distillation:** Extracts structured column values, findings, and verbatim quotes strictly from the saved operative bundle (up to 5 official sections per state).
4. **Deterministic checks and blind judge:** Verifies that every cited URL was fetched, every quote appears verbatim in the snapshot, and the statute fits the locked conduct scope before marking a state `found`.

## Sample output

See [examples/wiretapping-sample.json](examples/wiretapping-sample.json) for a 5-state wiretapping run (`AL`, `GA`, `NY`, `TX`, `WA`). It shows all three outcomes from the verification pipeline:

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

Every run writes both the JSON dataset (`survey_output.json`) and a companion Markdown summary (`survey_output.md`) with hyperlinked official citations, per-state timing, and a grouped triage queue (separating `blocked_needs_browser`, `site_unreachable` transitory outages, `failed_validation`, `failed_judge`, and `unusable_source`).

Run the offline test suite:

```bash
python -m unittest discover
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
