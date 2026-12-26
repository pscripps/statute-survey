"""Build a portable reader from a survey export and its saved evidence."""

import argparse
import base64
import hashlib
import json
import re
import sqlite3
from contextlib import closing, nullcontext
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .db import valid_capture
from .sources import is_official_url, load_routes
from .validate import normalize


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
            return ""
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
    left, right = max(0, start - 280), min(len(text), end + 320)
    while left and not text[left - 1].isspace():
        left -= 1
    while right < len(text) and not text[right].isspace():
        right += 1
    return (
        ("…" if left else "")
        + escape(text[left:start])
        + "<mark>"
        + escape(text[start:end])
        + "</mark>"
        + escape(text[end:right])
        + ("…" if right < len(text) else "")
    )


def label(value):
    return {
        "confirmed_absence": "No state statute found",
        "not_in_section": "Not stated in captured section",
    }.get(value, value.replace("_", " ").capitalize())


def rules(brief):
    for col in brief.get("columns", []):
        yield f"<h3>{escape(label(col['name']))}</h3>"
        for field in ("question", "baseline_rule"):
            if col.get(field):
                yield f"<p>{escape(col[field])}</p>"
        if col.get("require_in_section") and brief.get("universality") == "universal":
            yield "<p>The captured sections must state this rule.</p>"
        if col.get("boundary_examples"):
            yield "<ul>"
            for example in col["boundary_examples"]:
                yield f"<li>{escape(example)}</li>"
            yield "</ul>"


_WEB = re.compile(r"""https?://[^\s<>"']+""", re.IGNORECASE)


def source_label(url, title="", text=""):
    """Prefer a publisher's section identifier over generic site titles or file IDs."""
    parts = urlsplit(url)
    params = parse_qs(parts.query)
    if parts.hostname == "app.leg.wa.gov" and params.get("cite"):
        return "RCW " + params["cite"][0]
    if params.get("sectionNum"):
        return "§ " + params["sectionNum"][0].rstrip(".")
    if parts.fragment.startswith(("sec_", "section-")):
        return "§ " + parts.fragment[4 if parts.fragment.startswith("sec_") else 8 :]
    if params.get("secStart"):
        return "§ " + params["secStart"][0]
    if match := re.search(r"/Sections/0*([\d.]+)\.html", params.get("URL", [""])[0]):
        return "§ " + match[1]
    if match := re.search(r"/C(\d+-\w+)-S(\d+)_", parts.path):
        return f"§ {match[1]}-{match[2]}"
    if match := re.search(r"/HRS_0*(\d+)-0*(\d+)(?:_0*(\d+))?\.", parts.path):
        return f"HRS § {match[1]}-{match[2]}" + ("." + match[3] if match[3] else "")
    if match := re.match(r"CHAPTER ([\d.-]+)\s", text):
        return "Chapter " + match[1]
    if match := re.search(r"\bRS (\d+:\d+)\b", text[:90]):
        return "R.S. " + match[1]
    if match := re.match(r"(\d[\w.:-]*[.:-]\d+)[.\s]", text):
        return "§ " + match[1]
    title = " ".join(title.split()).rstrip(":")
    if match := re.match(r"((?:Section )?\d[\w.:-]*[.:-]\d+)[.\s]", title):
        return match[1]
    if (
        title
        and not _WEB.search(title)
        and len(title) <= 80
        and re.search(r"\d", title)
    ):
        return title
    if parts.fragment:
        return unquote(parts.fragment).replace("section-", "§ ")
    for param in ("section", "statute", "cite", "Section", "s"):
        if params.get(param):
            return "§ " + params[param][0]
    leaf = unquote(parts.path.rstrip("/").split("/")[-1])
    if any(ch.isdigit() for ch in leaf) and len(leaf) <= 55:
        return re.sub(r"\.(?:pdf|html?)$", "", leaf, flags=re.IGNORECASE).replace(
            "_", " "
        )
    return parts.hostname or "Official source"


def source(state, url, title=""):
    if not is_official_url(state, url):
        return ""
    if not title or _WEB.search(title):
        title = source_label(url)
    first, space, last = title.strip().rpartition(" ")
    return (
        f'<a class="cite" target="_blank" rel="noopener noreferrer" href="{escape(url)}">'
        f'{escape(first)}{space}<span class="linkEnd">{escape(last)}'
        '<svg class="icon small" aria-hidden="true"><use href="#external"/></svg></span>'
        '<span class="sr"> (new tab)</span></a>'
    )


def history(row, bundle):
    state = row["state"]

    def entries(item):
        if isinstance(item, dict):
            yield from entries(list(item.values()))
        elif isinstance(item, list):
            for value in item:
                yield from entries(value)
        elif isinstance(item, str) and item.strip():
            yield item

    records = [
        row.get(field)
        for field in (
            "exact_citation",
            "consulted_sections",
            "evidence",
            "issues",
            "reason",
            "failures",
            "consulted_urls",
            "stale_url",
            "operative_section_urls",
            "start_of_act_url",
        )
    ]
    records.extend(snap.get("final_url") for snap in bundle)
    seen = set()
    for item in dict.fromkeys(entries(records)):
        if item in seen or item == "Interactive publisher route":
            continue
        parts = []
        end = 0
        for match in _WEB.finditer(item):
            url = match[0].rstrip(".,);:")
            parts.append(escape(item[end : match.start()]))
            parts.append(source(state, url) or "Source outside the official registry")
            seen.add(url)
            end = match.start() + len(url)
        parts.append(escape(item[end:]))
        yield "<p>" + "".join(parts) + "</p>"
    if not seen:
        yield (
            "<p>Official portal · "
            + source(state, load_routes()[state].entry_url)
            + "</p>"
        )


def topic(key, title, body):
    return (
        f'<details data-topic="{key}"><summary>{escape(title)}</summary>'
        f'<div class="topicBody">{body}</div></details>'
    )


def finding(cell, heading, overview):
    text = cell.get("finding", "").strip()
    text = re.sub(rf"^{re.escape(heading)}\s*:\s*", "", text, flags=re.IGNORECASE)
    value = cell.get("value", "")
    # Retain the section and consent standard when the overview already
    # spells out the same conduct. Leave any further qualifications intact.
    rule = re.match(
        r"(Section [\d.]+) ((?:generally )?requires [^.]+? consent) (to [^.]+\.)(?= |$)",
        text,
    )
    if rule and cell.get("name") == "consent" and f"{rule[2]} {rule[3]}" in overview:
        return f"{rule[1]} {rule[2]}." + text[rule.end() :]
    if text and text.lower().rstrip(".") not in {
        overview.lower().rstrip("."),
        heading.lower(),
        value,
        value.replace("_", " "),
        "not in section",
        "not stated in captured section",
    }:
        return text
    if cell.get("name") == "consent" and value in {"one_party", "all_parties"}:
        return {
            "one_party": "One party’s consent generally suffices.",
            "all_parties": "All parties generally must consent.",
        }[value]
    if value == "not_in_section":
        return "The captured text does not address this question."
    if not value or value == "other":
        return "The survey gives no further detail."
    return f"The survey classifies this as {value.replace('_', ' ')}."


def proof(row, columns, bundle):
    state = row["state"]
    status = row["status"]
    yield f'<template id="proof-{state}">'
    links = []
    topics = []
    if status == "found":
        yield f'<p class="answer">{escape(row.get("overview", ""))}</p>'
        cells = {c["name"]: c for c in row["columns"]}
        operative = row.get("operative_section_urls", [])
        by_url = {}
        captures = []
        for snap in bundle:
            urls = (snap.get("requested_url"), snap["final_url"])
            if (
                operative
                and not any(u in operative for u in urls)
                and not any(c.get("source_url") in urls for c in cells.values())
            ):
                continue
            url = snap["final_url"]
            title = source_label(url, snap.get("title") or "", snap["cleaned_text"])
            for u in urls:
                if u:
                    by_url[u] = (snap, title)
            captures.append((url, title, snap))

        citation = row.get("exact_citation", "")
        start = row.get("start_of_act_url") or next(iter(by_url), "")
        if not start:
            start = next(
                (c["source_url"] for c in cells.values() if c.get("source_url")), ""
            )
        links.append(source(state, start, citation) or escape(citation))
        if len(captures) > 1:
            links.extend(source(state, url, title) for url, title, _ in captures)
        elif not captures:
            links.extend(source(state, u) for u in operative if u != start)

        excerpts = []
        yield '<ul role="list" class="requirements">'
        for col in columns:
            name = col["name"]
            heading = label(name)
            cell = cells.get(name, {})
            yield (
                f'<li class="requirement"><span><strong>{escape(heading)}:</strong> '
                f"{escape(finding(cell, heading, row.get('overview', '')))}</span></li>"
            )
            url = cell.get("source_url", "")
            if url not in by_url or not is_official_url(state, url):
                continue
            snap, title = by_url[url]
            context = quote_context(
                snap["cleaned_text"], cell.get("verbatim_quote", "")
            )
            if context:
                excerpts.append(
                    f"<p><strong>{escape(heading)}</strong> · {source(state, url, title)}</p>"
                    f"<p>{context}</p>"
                )
        yield "</ul>"
        if excerpts:
            topics.append(topic("quotes", "Statutory excerpts", "".join(excerpts)))
        for i, (url, title, snap) in enumerate(captures):
            summary = "Full captured statute text"
            if len(captures) > 1:
                summary += " · " + title
            topics.append(
                topic(
                    i,
                    summary,
                    f"<p>{source(state, url, title)} · Captured {escape(snap['captured_at_utc'][:10])}</p>"
                    f"<pre>{escape(snap['cleaned_text'])}</pre>",
                )
            )
    else:
        answer = {
            "confirmed_absence": "No state statute found governing this conduct in the official chapters checked.",
            "blocked_needs_browser": "Official state portal requires interactive browser access.",
            "failed_validation": "The captured sections could not support a complete answer.",
            "unusable_source": "The official source did not provide usable statutory text.",
            "site_unreachable": "The official site could not be reached.",
            "stale_unreachable": "The official site could not be reached to refresh the prior capture.",
            "missing": "This survey does not include this state.",
        }.get(status, "The survey could not establish a rule for this state.")
        yield f'<p class="answer">{answer}</p>'
        if status != "missing":
            topics.append(
                topic(
                    "sources", "Official sources checked", "".join(history(row, bundle))
                )
            )
            links.append(
                source(state, load_routes()[state].entry_url, "Official state portal")
            )
    if topics:
        yield '<div class="topics">' + "".join(topics) + "</div>"
    yield '<div class="citation"><div class="primaryLinks"><div class="links">'
    yield "".join(dict.fromkeys(links))
    yield "</div></div></div></template>"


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
    r"""(?P<web>https?://[^\s<>"']+)|(?:file://|/(?:Users|home|tmp|private|var/folders)/)"""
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
    if isinstance(value, (list, tuple)):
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
    for state in sorted(load_routes().keys() - rows.keys()):
        proofs.extend(proof({"state": state, "status": "missing"}, columns, []))
    data = {
        "names": {k: v.name for k, v in load_routes().items()},
        "rows": rows,
        "columns": [
            {k: c.get(k) for k in ("name", "question", "allowed_values")}
            for c in columns
        ],
        "compare": comparison_rows(compare) if compare else None,
    }
    title = escape(brief.get("topic") or brief.get("prompt") or "Statute survey")
    fields = {
        "title": title,
        "hidden": " hidden" if len(columns) < 2 else "",
        "options": "".join(
            f'<option value="{escape(c["name"])}"'
            + (" selected" if c["name"] == "consent" else "")
            + f">{escape(label(c['name']))}</option>"
            for c in columns
        ),
        "scope": escape(brief.get("conduct_scope", "")),
        "prompt": escape(brief.get("prompt") or "") or title,
        "rules": "\n".join(rules(brief)),
        "exclusions": "<p>Exclusions · "
        + escape(", ".join(brief["exclusions"]))
        + "</p>"
        if brief.get("exclusions")
        else "",
        "proofs": "\n".join(proofs),
        "data": json.dumps(data, sort_keys=True, ensure_ascii=False).replace(
            "<", r"\u003c"
        ),
    }
    template = Path(__file__).with_name("reader.html").read_text(encoding="utf-8")
    html = re.sub(r"@@(\w+)@@", lambda m: fields[m[1]], template)
    # HTML parsing normalizes line endings before Chrome checks script hashes.
    html = html.replace("\r\n", "\n").replace("\r", "\n")
    hashes = []
    for script in re.findall(r"<script\b[^>]*>(.*?)</script>", html, re.DOTALL):
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        hashes.append(f"'sha256-{digest}'")
    return html.replace("%%SCRIPT_HASHES%%", " ".join(hashes), 1)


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
            if state not in load_routes():
                continue
            ids = row.get("snapshot_ids", [])
            if not ids and db_path and row["status"] == "found":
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
