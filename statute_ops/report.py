import json
import os
import sqlite3
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path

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


def export_json(summary, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump(summary, f, indent=2, sort_keys=True, ensure_ascii=False)
        f.write("\n")
    os.replace(f.name, path)
