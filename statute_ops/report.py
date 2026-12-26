import json
import os
import sqlite3
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path
from urllib.parse import quote

from .db import read_result, verified_bundle
from .intake import ResearchBrief
from .validate import compute_schema_drift_warnings


def summarize_db(db_path, brief=None, *, bundles=None):
    with closing(
        sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        if brief is None:
            latest = db.execute(
                "SELECT brief FROM runs ORDER BY id DESC LIMIT 1"
            ).fetchone()
            brief = latest[0] if latest else None
        times = (None, None)
        if "wall_elapsed_s" in {r[1] for r in db.execute("PRAGMA table_info(runs)")}:
            times = (
                db.execute(
                    "SELECT wall_elapsed_s,sum_state_elapsed_s FROM runs WHERE brief=? ORDER BY id DESC LIMIT 1",
                    (brief,),
                ).fetchone()
                or times
            )
        rows = []
        for state, status, run, data in db.execute(
            "SELECT state,status,run,result FROM state_results WHERE brief=? ORDER BY state",
            (brief,),
        ):
            result = read_result(data)
            result.pop("_completeness_done", None)
            if status in {"found", "captured"}:
                bundle = verified_bundle(db, state, run, result)
                if not bundle:
                    continue
                if bundles is not None:
                    bundles[state] = bundle
            result.setdefault("retry_class", "none")
            result.setdefault("cache_status", "unknown")
            rows.append(dict(**result, state=state, status=status))
    brief_data = json.loads(brief) if brief else None
    warnings = (
        compute_schema_drift_warnings(rows, ResearchBrief.model_validate(brief_data))
        if brief_data and brief_data.get("columns")
        else []
    )
    return {
        "brief": brief_data,
        "rows": rows,
        "wall_elapsed_s": times[0],
        "sum_state_elapsed_s": times[1],
        "counts": dict(sorted(Counter(r["status"] for r in rows).items())),
        "warnings": warnings,
    }


def format_report(summary):
    lines = [
        *(f"{status}: {count}" for status, count in summary["counts"].items()),
        *summary["warnings"],
    ]
    rows = summary.get("rows", [])
    blocked = [r["state"] for r in rows if r["status"] == "blocked_needs_browser"]
    if blocked:
        lines.append(
            f"CAPTCHA / browser access required ({len(blocked)}): {', '.join(blocked)} "
            "(rerun with --interactive-captcha to resolve, or render with unresolved states marked)"
        )
    other_unresolved = [
        f"{r['state']} ({r['status']})"
        for r in rows
        if r["status"]
        in {
            "site_unreachable",
            "unusable_source",
            "failed_validation",
            "failed_judge",
            "rejected_off_topic",
            "timeout",
            "error",
        }
    ]
    if other_unresolved:
        lines.append(
            f"Other unresolved states ({len(other_unresolved)}): {', '.join(other_unresolved)}"
        )
    return "\n".join(lines)


def format_markdown_report(summary):
    rows = summary["rows"]
    found = [row for row in rows if row["status"] == "found"]
    columns = [col["name"] for col in (summary.get("brief") or {}).get("columns", [])]
    lines = ["# Survey summary", "", f"- Total states: {len(rows)}"]
    for key, label in (
        ("wall_elapsed_s", "Wall-clock seconds"),
        ("sum_state_elapsed_s", "Summed state seconds"),
    ):
        if summary.get(key) is not None:
            lines.append(f"- {label} (latest run): {summary[key]:.3f}")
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

    lines.extend(
        [
            "",
            "## Run details",
            "",
            "| State | Retry class | Cache status |",
            "| --- | --- | --- |",
        ]
    )
    for row in rows:
        lines.append(
            table_row(
                [
                    row["state"],
                    row.get("retry_class", "none"),
                    row.get("cache_status", "unknown"),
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


def export_html(summary, path, **options):
    from .render_html import render_html

    _write_report(render_html(summary, **options), path)
