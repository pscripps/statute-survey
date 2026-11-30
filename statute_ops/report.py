import json
import os
import sqlite3
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path
from urllib.parse import quote

from .db import snapshots_intact
from .intake import ResearchBrief
from .validate import compute_schema_drift_warnings


def summarize_db(db_path, brief=None):
    with closing(
        sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        if brief is None:
            latest = db.execute(
                "SELECT brief FROM runs ORDER BY id DESC LIMIT 1"
            ).fetchone()
            brief = latest[0] if latest else None
        rows = []
        for state, status, run, data in db.execute(
            "SELECT state,status,run,result FROM state_results WHERE brief=? ORDER BY state",
            (brief,),
        ):
            result = json.loads(data)
            if status == "found" and not snapshots_intact(db, state, run, result):
                continue
            rows.append(dict(**result, state=state, status=status))
    return {
        "brief": json.loads(brief) if brief else None,
        "rows": rows,
        "counts": dict(sorted(Counter(r["status"] for r in rows).items())),
        "warnings": compute_schema_drift_warnings(
            rows, ResearchBrief.model_validate_json(brief)
        )
        if brief
        else [],
    }


def format_report(summary):
    return "\n".join(
        [
            *(f"{status}: {count}" for status, count in summary["counts"].items()),
            *summary["warnings"],
        ]
    )


def format_markdown_report(summary):
    rows = summary["rows"]
    found = [row for row in rows if row["status"] == "found"]
    columns = [col["name"] for col in (summary.get("brief") or {}).get("columns", [])]
    lines = ["# Survey summary", "", f"- Total states: {len(rows)}"]
    times = [row["elapsed_s"] for row in rows if "elapsed_s" in row]
    if times:
        coverage = (
            f" ({len(times)} of {len(rows)} states timed)"
            if len(times) < len(rows)
            else ""
        )
        lines.append(f"- Total elapsed seconds: {sum(times):.1f}{coverage}")
    lines.extend(f"- {status}: {count}" for status, count in summary["counts"].items())
    lines.extend(["", f"## Found ({len(found)})", ""])

    def cell(value):
        return (
            " ".join(str(value).splitlines()).replace("\\", "\\\\").replace("|", "\\|")
        )

    def table_row(values):
        return "| " + " | ".join(values) + " |"

    headers = [
        "State",
        "Citation",
        *(cell(c.replace("_", " ").capitalize()) for c in columns),
        "Time (s)",
    ]
    lines.extend([table_row(headers), table_row(["---"] * len(headers))])
    for row in found:
        citation = cell(row["exact_citation"]).replace("[", "\\[").replace("]", "\\]")
        urls = row.get("operative_section_urls") or []
        url = row.get("start_of_act_url") or next(iter(urls), "")
        if url:
            dest = quote(url, safe=":/?#@!$&'*+,;=%~")
            citation = f"[{citation}]({dest})"
        values = {col["name"]: cell(col["value"]) for col in row["columns"]}
        lines.append(
            table_row(
                [
                    row["state"],
                    citation,
                    *(values.get(c, "") for c in columns),
                    str(row.get("elapsed_s", "")),
                ]
            )
        )

    lines.extend(["", "## Triage Queue"])
    for status in (
        "site_unreachable",
        "blocked_needs_browser",
        "failed_validation",
        "failed_judge",
        "rejected_off_topic",
        "unusable_source",
        "timeout",
        "error",
    ):
        group = [row for row in rows if row["status"] == status]
        if group:
            label = (
                " (transitory outage, recheck later)"
                if status == "site_unreachable"
                else ""
            )
            lines.extend(["", f"### {status}{label}", ""])
            lines.extend(f"- {row['state']}" for row in group)
    return "\n".join(lines) + "\n"


def _write_report(content, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as f:
        f.write(content)
    os.replace(f.name, path)


def export_json(summary, path):
    _write_report(
        json.dumps(summary, indent=2, sort_keys=True, ensure_ascii=False) + "\n", path
    )


def export_markdown(summary, path):
    _write_report(format_markdown_report(summary), path)
