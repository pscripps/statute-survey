"""Build a portable reader from a survey export and its saved evidence."""

import argparse
import json
import re
import sqlite3
from contextlib import closing, nullcontext
from html import escape
from pathlib import Path

from .db import valid_capture
from .sources import is_official_url, load_routes
from .validate import normalize

GRID = """
AK .. .. .. .. .. .. .. .. .. .. ME
.. .. .. .. .. .. .. .. .. VT NH ..
WA ID MT ND MN WI .. MI .. NY MA RI
OR NV WY SD IA IL IN OH PA NJ CT ..
CA UT CO NE MO KY WV VA MD DE .. ..
.. AZ NM KS AR TN NC SC .. .. .. ..
HI .. .. OK LA MS AL GA .. .. .. ..
.. .. .. TX .. .. .. .. FL .. .. ..
"""


def tiles():
    for y, line in enumerate(GRID.strip().splitlines()):
        for x, state in enumerate(line.split()):
            if state != "..":
                yield (
                    f'<g data-state="{state}" tabindex="0" role="button" '
                    f'transform="translate({x * 50 + 2} {y * 41 + 2})">'
                    f"<title>{load_routes()[state].name}</title>"
                    f'<rect width="46" height="37" rx="4"/>'
                    f'<text x="23" y="24">{state}</text></g>'
                )


def quote_context(text, quote):
    # Match with the validator's equivalences but display the publisher's typography.
    needle = normalize(quote).lower()
    if not needle:
        return ""
    start = text.find(quote)
    end = start + len(quote)
    if start < 0:
        start = normalize(text).lower().find(needle)
        if start < 0:
            return escape(quote)
        offsets = []
        for match in re.finditer(r"\S+", text):
            positions = [i for i in range(*match.span()) if text[i] != "\u200b"]
            if positions:
                if offsets:
                    offsets.append(match.start() - 1)
                # Lowercasing can expand one source character into two.
                for i in positions:
                    offsets.extend([i] * len(text[i].lower()))
            if len(offsets) >= start + len(needle):
                break
        start, end = offsets[start], offsets[start + len(needle) - 1] + 1
    return (
        ("…" if start > 210 else "")
        + escape(text[max(0, start - 210) : start])
        + "<mark>"
        + escape(text[start:end])
        + "</mark>"
        + escape(text[end : end + 210])
        + ("…" if end + 210 < len(text) else "")
    )


def source(state, url):
    if not is_official_url(state, url):
        return ""
    return f'<a target="_blank" rel="noopener noreferrer" href="{escape(url)}">{escape(url)}</a>'


def proof(row, columns, bundle):
    state = row["state"]
    by_url = {s[k]: s for s in bundle for k in ("requested_url", "final_url")}
    yield f'<template id="proof-{state}">'
    yield f'<p class="label">{escape(row["status"].replace("_", " "))}</p><h2>{load_routes()[state].name}</h2>'
    if row["status"] == "found":
        yield f"<strong>{escape(row.get('exact_citation', ''))}</strong> · Edition {escape(row.get('code_edition', 'unknown'))}"
        yield f"<p>{escape(row.get('overview', ''))}</p>"
        cells = {c["name"]: c for c in row["columns"]}
        for col in columns:
            cell = cells.get(col["name"])
            if not cell:
                continue
            url = cell.get("source_url", "")
            text = by_url.get(url, {}).get("cleaned_text", "")
            context = quote_context(text, cell.get("verbatim_quote", ""))
            yield f"<h3>{escape(col['name'].replace('_', ' ').title())} <span>{escape(cell['value'].replace('_', ' '))}</span></h3>"
            yield f"<p>{escape(cell.get('finding', ''))}</p>"
            if context:
                yield f"<blockquote>{context}</blockquote>"
            yield source(state, url)
        if bundle:
            yield "<h3>Operative snapshots</h3>"
        for snap in bundle:
            yield f"<p>Captured {escape(snap['captured_at_utc'])}<br>{source(state, snap['final_url'])}</p>"
            yield f"<details><summary>Full cleaned text</summary><pre>{escape(snap['cleaned_text'])}</pre></details>"
    yield "</template>"


def comparison_rows(summary):
    return {
        r["state"]: {
            "status": r["status"],
            "citation": r.get("exact_citation", ""),
            "values": {c["name"]: c["value"] for c in r.get("columns", [])},
        }
        for r in summary["rows"]
        if r["state"] in load_routes()
    }


_PATH_OR_URL = re.compile(
    r"""(?P<web>https?://[^\s<>"']+)|(?:file://|/(?:Users|home)/)"""
    # Permit spaces within directories and filenames without consuming trailing prose.
    r"""(?:(?:[^/\s<>"':.]+ +)*[^/\s<>"':]*/)*"""
    r"""(?:(?:[^/\s<>"':.]+ +)+[^/\s<>"':.]+\.[a-z][a-z0-9]*\b|[^/\s<>"']*)""",
    re.IGNORECASE,
)


def _portable(value):
    # Redact before escaping, JSON serialization, or slicing a quote for display.
    if isinstance(value, str):
        return _PATH_OR_URL.sub(lambda m: m["web"] or "[local path]", value)
    if isinstance(value, dict):
        return {_portable(k): _portable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_portable(v) for v in value]
    return value


def render_html(summary, *, bundles=None, compare=None):
    summary = _portable(summary)
    bundles = _portable(bundles or {})
    compare = _portable(compare)
    brief = summary.get("brief") or {}
    columns = brief.get("columns", [])
    rows = comparison_rows(summary)
    proofs = []
    for row in summary["rows"]:
        state = row["state"]
        if state not in rows:
            continue
        rows[state]["search"] = " ".join(
            [
                row.get("overview", ""),
                *(c.get("finding", "") for c in row.get("columns", [])),
            ]
        )
        proofs.extend(proof(row, columns, bundles.get(state, [])))
    data = {
        "names": {k: v.name for k, v in load_routes().items()},
        "rows": rows,
        "columns": [
            {k: c.get(k) for k in ("name", "question", "allowed_values")}
            for c in columns
        ],
        "compare": comparison_rows(compare) if compare else None,
    }
    fields = {
        "topic": escape(brief.get("topic", "Statute survey")),
        "scope": escape(brief.get("conduct_scope", "")),
        "prompt": escape(brief.get("prompt", "")),
        "count": f"{sum(r['status'] == 'found' for r in rows.values())} / {len(rows)}",
        "tiles": "".join(tiles()),
        "proofs": "\n".join(proofs),
        "data": json.dumps(data, sort_keys=True, ensure_ascii=False).replace(
            "<", r"\u003c"
        ),
    }
    template = Path(__file__).with_name("reader.html").read_text(encoding="utf-8")
    return re.sub(r"@@(\w+)@@", lambda m: fields[m[1]], template)


def load_bundles(summary, db_path=None, snapshots_dir=None):
    """Select exact digests, including prior runs. Older exports use their matching checkpoint."""
    bundles = {}
    connection = nullcontext()
    if db_path:
        uri = Path(db_path).resolve().as_uri() + "?mode=ro"
        connection = closing(sqlite3.connect(uri, uri=True))
    with connection as db:
        for row in summary["rows"]:
            state = row["state"]
            if state not in load_routes() or row["status"] != "found":
                continue
            ids = row.get("snapshot_ids", [])
            if not ids and db_path:
                for run, result in db.execute(
                    "SELECT run,result FROM state_results WHERE state=? AND status='found'",
                    (state,),
                ):
                    saved = json.loads(result)
                    if (
                        saved.get("columns") == row["columns"]
                        and saved.get("exact_citation") == row["exact_citation"]
                    ):
                        ids = saved.get("snapshot_ids") or [
                            r[0]
                            for r in db.execute(
                                "SELECT sha256 FROM snapshots WHERE state=? AND run=? ORDER BY rowid",
                                (state, run),
                            )
                        ]
                        break
            for digest in ids:
                if not re.fullmatch("[a-f0-9]{64}", digest):
                    continue
                path = (
                    Path(snapshots_dir) / state / (digest[:12] + ".json")
                    if snapshots_dir
                    else None
                )
                if path and path.is_file():
                    snap = json.loads(path.read_text())
                elif db_path:
                    record = db.execute(
                        "SELECT capture FROM snapshots WHERE state=? AND sha256=?",
                        (state, digest),
                    ).fetchone()
                    if not record:
                        continue
                    snap = json.loads(record[0])
                else:
                    continue
                if valid_capture(snap, state, digest):
                    bundles.setdefault(state, []).append(snap)
    return bundles


def main(argv=None):
    from .report import export_html

    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("summary-json", "output-html", "db", "snapshots-dir", "compare-json"):
        parser.add_argument(
            "--" + name, type=Path, required=name in ("summary-json", "output-html")
        )
    args = parser.parse_args(argv)
    if args.output_html.resolve() in {
        p.resolve() for p in (args.summary_json, args.compare_json, args.db) if p
    }:
        parser.error("Choose a separate HTML output file")
    summary = json.loads(args.summary_json.read_text())
    compare = json.loads(args.compare_json.read_text()) if args.compare_json else None
    export_html(
        summary,
        args.output_html,
        bundles=load_bundles(summary, args.db, args.snapshots_dir),
        compare=compare,
    )


if __name__ == "__main__":
    main()
