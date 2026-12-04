import argparse
import fcntl
import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from . import constants as C
from .codex_client import CodexClient, SearchlessDiscoveryError
from .db import SurveyDB
from .deadline import bounded_timeout, worker_deadline
from .intake import ResearchBrief, build_locked_brief
from .report import export_json, export_markdown, format_report, summarize_db
from .snapshot import HumanSkipped, RestrictedRedirect, SnapshotFetcher
from .sources import is_lexis_gated, is_official_url, load_routes
from .validate import validate_row


def wiretapping():
    columns = [
        (
            "consent",
            "Whose consent permits interception?",
            ["one_party", "all_parties", "mixed"],
        ),
        (
            "definitions",
            "Which communications are covered?",
            ["wire", "oral", "electronic", "multiple"],
        ),
        (
            "exceptions",
            "What exceptions permit interception?",
            ["enumerated", "not_in_section"],
        ),
        (
            "criminal_penalty",
            "What criminal penalty is specified?",
            ["felony", "misdemeanor", "mixed"],
        ),
        (
            "civil_remedy",
            "What civil remedy is available?",
            ["damages", "injunction", "multiple"],
        ),
    ]
    return build_locked_brief(
        prompt="Across states, compare statutory consent requirements for recording private communications.",
        topic="Wiretapping",
        conduct_scope="Private interception or recording of wire, oral or electronic communications.",
        exclusions=["Silent voyeurism", "Government investigative orders"],
        universality="universal",
        columns=[
            {"name": n, "question": q, "allowed_values": v, "allow_other": True}
            for n, q, v in columns
        ],
    )


@contextmanager
def runner_lock():
    path = Path("/tmp") / f"statute-survey-{os.getuid()}.lock"
    with path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("Concurrency lock held by another runner") from exc
        yield


class StateDeadlineExpired(RuntimeError):
    pass


@contextmanager
def state_deadline(threaded=False):
    if threaded:
        token = worker_deadline.set(time.monotonic() + 1200)
        try:
            yield
            bounded_timeout(1)
        finally:
            worker_deadline.reset(token)
        return

    def expired(*_):
        raise StateDeadlineExpired("State deadline exceeded")

    old = signal.signal(signal.SIGALRM, expired)
    signal.alarm(1200)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def process_state(state, brief, client, fetcher, db):
    route = load_routes()[state]
    gated = is_lexis_gated(route, route.entry_url)
    if gated and not fetcher.interactive_captcha:
        return "blocked_needs_browser", {"reason": "Interactive publisher route"}
    feedback = None
    absence_notes = []
    restricted_redirect = False
    failures = []
    remaining = C.MAX_CANDIDATE_URLS_PER_STATE
    for _ in range(C.MAX_DISCOVERY_CALLS_PER_STATE):
        if fetcher.interactive_captcha:
            print(f"{state}: discovering official URLs...", file=sys.stderr, flush=True)
        db.attempt(state, "discover", feedback)
        try:
            discovery = client.discover_state(state, brief, route, feedback=feedback)
        except SearchlessDiscoveryError as exc:
            feedback = str(exc)
            continue
        db.attempt(state, "discovery_result", discovery)
        candidates = discovery["official_urls"][:remaining]
        remaining -= len(candidates)
        urls = list(dict.fromkeys(u for u in candidates if is_official_url(state, u)))
        if fetcher.interactive_captcha:
            urls = [
                u
                for u in urls
                if not u.lower().split("#")[0].split("?")[0].endswith(".pdf")
            ]
            if gated or not urls:
                urls = [route.entry_url]
        elif gated and not urls:
            urls = [route.entry_url]
        usable = []
        for url in urls[: C.MAX_OPERATIVE_SNAPSHOTS_PER_STATE]:
            db.attempt(state, "fetch", url)
            try:
                snap = fetcher.fetch(state, url, discovery["expected_cite_tokens"])
            except HumanSkipped:
                return "blocked_needs_browser", {"reason": "Human skipped capture"}
            except RestrictedRedirect as exc:
                restricted_redirect = True
                failures.append(f"{url}: {exc}")
                db.attempt(state, "restricted_redirect", str(exc))
                continue
            if (
                fetcher.visible_browser
                and not fetcher.interactive_captcha
                and snap["fetch_barrier"] == "lexis-captcha"
            ):
                return "blocked_needs_browser", {"reason": "Publisher challenge"}
            if snap["usability_ok"]:
                usable.append(snap)
            else:
                failures.append(
                    f"{url}: HTTP {snap['http_status']} {snap['usability_reason']}"
                )
        if usable:
            break
        if urls:
            feedback = "Find alternate official URLs. Failed captures: " + ", ".join(
                failures
            )
            continue
        if (
            brief.universality == "patchwork"
            and not discovery["official_urls"]
            and discovery["suspected_absence"]
            and discovery["notes"].strip()
        ):
            absence_notes.append(discovery["notes"])
            if len(absence_notes) == 2:
                return "confirmed_absence", {"evidence": absence_notes}
            feedback = "Independently check another official index or statutory title before confirming absence."
            continue
        feedback = (
            "No usable official URLs returned. Search the supplied registry domains."
        )
    else:
        barriers = db.capture_barriers(state)
        status = "unusable_source"
        if gated or barriers & {"bot-block", "lexis-captcha"}:
            status = "blocked_needs_browser"
        elif barriers == {"unreachable"} and not restricted_redirect:
            status = "site_unreachable"
        return status, {
            "reason": feedback,
            "failures": failures,
        }

    start_url = discovery["start_of_act_url"]
    if not any(start_url in (s["requested_url"], s["final_url"]) for s in usable):
        start_url = usable[0]["final_url"]

    def distill(feedback=None):
        if fetcher.interactive_captcha:
            print(f"{state}: distilling...", file=sys.stderr, flush=True)
        db.attempt(state, "distill", feedback)
        distilled = client.distill_state(state, brief, usable, feedback=feedback)
        db.attempt(state, "distilled", distilled)
        row = dict(distilled, start_of_act_url=start_url)
        return row, validate_row(row, brief, route, usable)

    row, errors = distill()
    if errors:
        row, errors = distill(errors)
    if errors:
        return "failed_validation", {"issues": errors}
    for attempt in range(2):
        if fetcher.interactive_captcha:
            print(f"{state}: judging...", file=sys.stderr, flush=True)
        db.attempt(state, "judge")
        judgment = client.judge_state(state, brief, row, usable)
        db.attempt(state, "judgment", judgment)
        if judgment["verdict"] == "reject_off_topic" or not judgment["on_topic"]:
            return "rejected_off_topic", {"issues": judgment["issues"]}
        checks = (
            "on_topic",
            "citations_verified",
            "quotes_support_claims",
            "overview_faithful",
        )
        if judgment["verdict"] == "approve" and all(judgment[k] for k in checks):
            return "found", row
        if attempt == 0:
            row, errors = distill(judgment["issues"])
            if errors:
                return "failed_validation", {"issues": errors}
    return "failed_judge", {"issues": judgment["issues"]}


def run_pipeline(
    brief,
    states,
    db_path,
    snapshots_dir,
    output_json,
    max_states=C.APPROVED_TOTAL_STATE_CAP,
    rerun=False,
    concurrency=1,
    visible_browser=False,
    interactive_captcha=False,
):
    if type(concurrency) is not int or not 1 <= concurrency <= C.MAX_CONCURRENT_STATES:
        raise ValueError(f"concurrency must be 1..{C.MAX_CONCURRENT_STATES}")
    states = list(dict.fromkeys(s.strip().upper() for s in states))
    if not 1 <= len(states) <= max_states <= C.APPROVED_TOTAL_STATE_CAP:
        raise ValueError("Run exceeds approved state cap or is empty")
    if set(states) - load_routes().keys():
        raise ValueError("Unknown state")
    key = brief.model_dump_json()
    path = Path(db_path)
    dest = Path(output_json).resolve()
    markdown = Path(output_json).with_suffix(".md")
    if markdown.resolve() == dest:
        raise ValueError("JSON and Markdown output paths must differ")
    if {dest, markdown.resolve()} & {
        path.resolve(),
        Path(str(path.resolve()) + "-wal"),
        Path(str(path.resolve()) + "-shm"),
    }:
        raise ValueError("Output must be separate from SQLite")
    with runner_lock():
        if path.exists() and path.stat().st_size:
            conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
            try:
                prior = {
                    s
                    for (batch,) in conn.execute("SELECT states FROM runs")
                    for s in json.loads(batch)
                }
            finally:
                conn.close()
            if len(prior.union(states)) > C.APPROVED_TOTAL_STATE_CAP:
                raise ValueError("Database exceeds cumulative state cap")
        path.parent.mkdir(parents=True, exist_ok=True)
        db = SurveyDB(path)
        try:
            db.start(key, states)
            db.verify_found_states()
            client = CodexClient()
            fetcher = SnapshotFetcher(
                snapshots_dir,
                db.capture,
                visible_browser=visible_browser,
                interactive_captcha=interactive_captcha,
            )
            pending = [state for state in states if not db.finished(state) or rerun]

            def run_state(state):
                started = time.monotonic()
                try:
                    with state_deadline(threaded=concurrency > 1):
                        status, result = process_state(
                            state, brief, client, fetcher, db
                        )
                except (
                    StateDeadlineExpired,
                    TimeoutError,
                    subprocess.TimeoutExpired,
                ) as exc:
                    status, result = "timeout", {"reason": str(exc)[:500]}
                except Exception as exc:  # noqa: BLE001 - checkpoint an unexpected state failure.
                    status, result = "error", {"reason": str(exc)[:500]}
                result["elapsed_s"] = round(time.monotonic() - started, 1)
                if fetcher.interactive_captcha:
                    print(f"{state}: -> {status}", file=sys.stderr, flush=True)
                db.finish(state, status, result)

            if concurrency == 1:
                for state in pending:
                    run_state(state)
            else:
                with ThreadPoolExecutor(max_workers=concurrency) as pool:
                    list(pool.map(run_state, pending))
        finally:
            db.conn.close()
            summary = summarize_db(path, key)
            export_json(summary, output_json)
            export_markdown(summary, markdown)
            print(format_report(summary))
        return summary


def main(argv=None):
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--topic-preset", choices=["wiretapping"])
    group.add_argument("--brief-json", type=Path)
    parser.add_argument("--states", required=True)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--snapshots-dir", type=Path, required=True)
    parser.add_argument("--output-json", type=Path, required=True)
    parser.add_argument("--max-states", type=int, default=C.APPROVED_TOTAL_STATE_CAP)
    parser.add_argument("--rerun", action="store_true")
    parser.add_argument(
        "--concurrency",
        type=int,
        choices=range(1, C.MAX_CONCURRENT_STATES + 1),
        default=1,
    )
    parser.add_argument("--visible-browser", action="store_true")
    parser.add_argument("--interactive-captcha", action="store_true")
    args = parser.parse_args(argv)
    try:
        brief = (
            ResearchBrief.model_validate_json(args.brief_json.read_text())
            if args.brief_json
            else wiretapping()
        )
        run_pipeline(
            brief,
            args.states.split(","),
            args.db,
            args.snapshots_dir,
            args.output_json,
            args.max_states,
            args.rerun,
            args.concurrency,
            args.visible_browser,
            args.interactive_captcha,
        )
    except ValueError as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
