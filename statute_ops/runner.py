import argparse
import fcntl
import hashlib
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from pydantic import ValidationError

from . import constants as C
from .codex_client import CodexClient, SearchlessDiscoveryError, search_counts
from .db import SurveyDB
from .deadline import bounded_timeout, worker_deadline
from .intake import ResearchBrief, build_locked_brief, load_brief_json
from .report import (
    export_json,
    export_markdown,
    format_report,
    summarize_db,
)
from .snapshot import (
    HumanSkipped,
    RestrictedRedirect,
    SnapshotFetcher,
    is_windowed,
    section_patterns,
)
from .sources import is_gated_portal, is_official_url, load_routes
from .validate import citation_tokens, normalize, uncovered_sections, validate_row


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
            {
                "name": n,
                "question": q,
                "allowed_values": v,
                "allow_other": True,
                "core": n in {"consent", "criminal_penalty", "civil_remedy"},
                "require_in_section": n == "consent",
                "boundary_examples": (
                    "General all-party consent rule with narrow emergency, threat, or harassment carve-outs (e.g., WA RCW 9.73.030) -> all_parties (put carve-outs in exceptions).",
                    "One-party consent for telephone/electronic calls but all-party notice for in-person conversations (e.g., OR ORS 165.540) -> mixed.",
                    "One-party criminal eavesdropping rule alongside a separate all-party civil telephone-recording rule (e.g., CT §§ 53a-189 and 52-570d) -> mixed.",
                    "Statute prohibits eavesdropping on private discourse 'of others' without all-party consent and does not state in the statutory text whether a participant qualifies (e.g., MI MCL 750.539c) -> other (state the statutory ambiguity plainly without citing case law).",
                )
                if n == "consent"
                else (),
                "baseline_rule": (
                    "Classify ordinary private recording by a participant. Exclude officer-directed "
                    "exceptions, offense grading, and narrow carve-outs (such as emergency, threat, or "
                    "harassing-call exceptions, which belong in exceptions rather than mixed). Use mixed "
                    "only when the ordinary baseline consent rule itself splits by communication medium "
                    "(e.g., telephone vs. in-person) or by separate criminal vs. civil liability regimes."
                    if n == "consent"
                    else None
                ),
            }
            for n, q, v in columns
        ],
    )


@contextmanager
def runner_lock(db_path):
    key = hashlib.sha256(os.fsencode(Path(db_path).resolve().parent)).hexdigest()
    path = Path("/tmp") / f"statute-survey-{os.getuid()}-{key}.lock"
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


def strip_fragment(url):
    parts = urlsplit(url)
    return urlunsplit(parts._replace(fragment="")), parts.fragment


def official_links(state, note):
    for raw in re.findall(r"https?://[^\s<>\"']+", note):
        url = raw.rstrip(".,);")
        if is_official_url(state, url):
            yield url


def documented_absence(state, note, prior):
    """Each negative search must document affirmative official checks, URLs, and why no statute applies."""
    text = normalize(note).casefold()
    stripped = normalize(re.sub(r"[^a-z0-9]+", " ", re.sub(r"https?://\S+", "", text)))
    prior_texts = {normalize(n).casefold() for n in prior}
    prior_stripped = {
        normalize(re.sub(r"[^a-z0-9]+", " ", re.sub(r"https?://\S+", "", p)))
        for p in prior_texts
    }
    if not stripped or text in prior_texts or stripped in prior_stripped:
        return False
    if re.search(
        r"\b(?:blocked|captcha|unreachable|inaccessible|unavailable|offline|outage|"
        r"server error|(?:http|status|error|code)\s*[45]\d\d|timeout|timed out|"
        r"access denied|no access|cannot access|failed to load|could not load|"
        r"unable to load|failed to open|could not open|unable to open|cannot open|"
        r"connection (?:reset|refused|error|failed)|site (?:is )?down|"
        r"did not check|didn't check|not checked|never checked|"
        r"unable to check|could not check|couldn't check|unable to access|"
        r"could not access|couldn't access|did not search|didn't search|"
        r"not searched|could not search|unable to search|did not review|"
        r"not reviewed)\b",
        text,
    ):
        return False
    checked = re.search(
        r"\b(?:checked|searched|reviewed|inspected|consulted|examined|verified|"
        r"lists?|contains?|shows?)\b",
        text,
    )
    explanation = re.search(
        r"\b(?:no|none|not|only|limited|solely|exclusively|outside|excludes?|"
        r"omits?|lacks?|unrelated|inapplicable|disregarded|rather than|without)\b",
        text,
    )
    return bool(checked and explanation and any(official_links(state, note)))


class StateWork:
    def __init__(
        self,
        state,
        brief,
        client,
        fetcher,
        db,
        *,
        rerun,
        refresh,
        skip_completeness,
        judge_model,
        flagged_judge_model,
        flagged_judge_effort,
        capture_only=False,
    ):
        self.state = state
        self.brief = brief
        self.client = client
        self.fetcher = fetcher
        self.db = db
        self.route = load_routes()[state]
        self.gated = is_gated_portal(self.route, self.route.entry_url)
        self.rerun = rerun
        self.refresh = refresh
        self.skip_completeness = skip_completeness
        self.capture_only = capture_only
        self.baseline = judge_model, C.DEFAULT_JUDGE_EFFORT
        self.flagged = flagged_judge_model, flagged_judge_effort
        if hasattr(brief, "columns"):
            self.legacy_key = brief.model_dump_json(
                exclude={
                    "columns": {
                        "__all__": {
                            "core",
                            "baseline_rule",
                            "boundary_examples",
                            "require_in_section",
                        }
                    }
                }
            )
        else:
            self.legacy_key = brief.model_dump_json()
        self.discovery_urls = []
        self.attempted = set()
        self.rewindowed = set()
        self.fetch_count = 0
        self.prior = []
        self.usable = []
        self.meta = {
            **{
                stage + "_s": 0.0
                for stage in ("discover", "fetch", "distill", "completeness", "judge")
            },
            "models": {},
            "discover_calls": 0,
            "distill_calls": 0,
            "judge_calls": 0,
            "completeness_calls": 0,
            "discover_search_count": 0,
            "completeness_search_count": 0,
            "cache_status": "fresh",
        }

    @contextmanager
    def stage(self, name, detail=None, model=None, effort=None, *, repair=False):
        self.db.attempt(self.state, name, detail)
        if model:
            key = name + "_repair" if repair else name
            self.meta["models"][key] = {"model": model, "effort": effort}
            self.meta[name + "_calls"] += 1
        search = name in {"discover", "completeness"}
        if search:
            token = search_counts.set([])
        started = time.perf_counter()
        try:
            yield
        finally:
            self.meta[name + "_s"] += round(time.perf_counter() - started, 4)
            if search:
                self.meta[name + "_search_count"] += sum(search_counts.get())
                search_counts.reset(token)

    def capture(self, url, hints, *, replace_idx=None):
        base, _ = strip_fragment(url)
        self.fetch_count += 1
        self.attempted.add(base)
        with self.stage("fetch", base):
            try:
                snap = self.fetcher.fetch(self.state, base, hints)
            except RestrictedRedirect as exc:
                self.db.attempt(self.state, "restricted_redirect", str(exc))
                return None
        self.attempted.add(strip_fragment(snap["final_url"])[0])
        if snap["usability_ok"]:
            if replace_idx is not None:
                self.usable[replace_idx] = snap
            else:
                self.usable.append(snap)
        return snap

    def discover(self):
        feedback = None
        absence_notes = []
        failures = []
        barriers = set()
        for _ in range(1 if self.gated else C.MAX_DISCOVERY_CALLS_PER_STATE):
            if self.gated:
                discovery = {
                    "official_urls": [self.route.entry_url],
                    "expected_cite_tokens": self.db.hints(self.state, self.legacy_key),
                    "start_of_act_url": self.route.entry_url,
                }
            else:
                try:
                    with self.stage(
                        "discover",
                        feedback,
                        C.DEFAULT_DISCOVERY_MODEL,
                        C.DEFAULT_DISCOVERY_EFFORT,
                    ):
                        discovery = self.client.discover_state(
                            self.state, self.brief, self.route, feedback=feedback
                        )
                except SearchlessDiscoveryError as exc:
                    feedback = str(exc)
                    continue
                self.db.attempt(self.state, "discovery_result", discovery)
            grouped = {}
            for url in dict.fromkeys(discovery["official_urls"]):
                base, frag = strip_fragment(url)
                self.discovery_urls.append(base)
                if is_official_url(self.state, base) and not (
                    self.fetcher.interactive_captcha
                    and base.lower().split("?")[0].endswith(".pdf")
                ):
                    bucket = grouped.setdefault(base, [])
                    if frag:
                        bucket.append(frag)
            if self.fetcher.interactive_captcha and not grouped:
                grouped[self.route.entry_url] = []
            for base, frag_hints in list(grouped.items())[
                : C.MAX_OPERATIVE_SNAPSHOTS_PER_STATE
            ]:
                if (
                    base in self.attempted
                    or self.fetch_count >= C.MAX_CANDIDATE_URLS_PER_STATE
                ):
                    continue
                hints = list(
                    dict.fromkeys([*discovery["expected_cite_tokens"], *frag_hints])
                )
                snap = self.capture(base, hints)
                if snap is None:
                    failures.append(f"{base}: restricted redirect")
                    barriers.add("restricted")
                    continue
                if not snap["usability_ok"]:
                    barriers.add(snap["fetch_barrier"])
                    failures.append(
                        f"{base}: HTTP {snap['http_status']} {snap['usability_reason']}"
                    )
                    if (
                        self.fetcher.visible_browser
                        and snap["fetch_barrier"] == "lexis-captcha"
                    ):
                        return "blocked_needs_browser", {
                            "reason": "Publisher challenge"
                        }
            if self.usable:
                self.start_url = strip_fragment(discovery["start_of_act_url"])[0]
                return None
            if grouped:
                feedback = (
                    "Find alternate official URLs. Failed captures: "
                    + ", ".join(failures)
                )
            elif (
                not discovery["official_urls"]
                and discovery["suspected_absence"]
                and discovery["notes"].strip()
            ):
                note = discovery["notes"].strip()
                if documented_absence(self.state, note, absence_notes):
                    absence_notes.append(note)
                if len(absence_notes) == 2:
                    return "confirmed_absence", {
                        "evidence": absence_notes,
                        "consulted_urls": list(
                            dict.fromkeys(
                                url
                                for n in absence_notes
                                for url in official_links(self.state, n)
                            )
                        ),
                    }
                feedback = (
                    "Independently check another official index or statutory title and include "
                    "the checked official URLs and why no statute applies before confirming absence."
                )
            else:
                feedback = "No usable official URLs returned. Search the supplied registry domains."
        barriers.update(self.db.capture_barriers(self.state))
        status = "unusable_source"
        if self.gated or barriers & {"bot-block", "lexis-captcha"}:
            status = "blocked_needs_browser"
        elif barriers == {"unreachable"}:
            status = "site_unreachable"
        return status, {"reason": feedback, "failures": failures}

    def prepare(self):
        can_reuse = (
            self.rerun
            or self.refresh
            or (
                not self.capture_only
                and (
                    self.state in self.db.verified
                    or bool(self.db.capture_key(self.state))
                )
            )
        )
        old = self.db.prior_bundle(self.state, self.legacy_key) if can_reuse else []
        if not old and (self.rerun or self.refresh):
            # Track 1 saved core and baseline_rule, before calibration examples.
            key = self.db.track1_key(self.state, self.legacy_key)
            if key:
                self.legacy_key = key
                old = self.db.prior_bundle(self.state, key)
        self.prior = old
        if old:
            if self.refresh:
                self.meta["cache_status"] = "refreshing"
            self.discovery_urls = self.db.discovery_urls(self.state, self.legacy_key)
        if old and not self.refresh:
            self.usable = old
            self.meta["cache_status"] = "reused_disk"
        elif self.gated and not self.fetcher.interactive_captcha:
            return "blocked_needs_browser", {"reason": "Interactive publisher route"}
        elif not old:
            return self.discover()
        previous = self.db.previous.get(self.state)
        self.start_url = (
            (previous["start_of_act_url"] if previous else None)
            or self.db.prior_start_url(self.state, self.legacy_key)
            or old[0]["final_url"]
        )
        if not self.refresh:
            return None
        hints = self.db.hints(self.state, self.legacy_key)
        same = bool(previous)
        for prior in old:
            targets = [
                t
                for t in hints
                if any(
                    re.search(p, prior["cleaned_text"], re.IGNORECASE)
                    for p in section_patterns([t])
                )
            ]
            snap = self.capture(prior["requested_url"], targets)
            if not snap or not snap["usability_ok"]:
                barrier = snap["fetch_barrier"] if snap else "restricted"
                if barrier in {"bot-block", "lexis-captcha"}:
                    status = "blocked_needs_browser"
                elif barrier == "unreachable":
                    status = "site_unreachable"
                else:
                    status = "unusable_source"
                return status, {
                    "reason": "Refresh failed. Prior evidence retained.",
                    "stale_url": prior["requested_url"],
                }
            same &= all(prior[k] == snap[k] for k in ("content_sha256", "final_url"))
        self.meta["cache_status"] = "refreshed"
        # Preserve review provenance across repeated zero-call refreshes.
        if same:
            complete = previous.get(
                "_completeness_done", bool(previous.get("completeness_calls"))
            )
            if self.skip_completeness or complete:
                self.meta["cache_status"] = "unchanged"
                return "found", dict(previous, _completeness_done=complete)

    def distill(
        self,
        feedback=None,
        *,
        model=C.DEFAULT_DISTILL_MODEL,
        effort=C.DEFAULT_DISTILL_EFFORT,
        repair=False,
    ):
        with self.stage("distill", feedback, model, effort, repair=repair):
            distilled = self.client.distill_state(
                self.state,
                self.brief,
                list(self.usable),
                feedback=feedback,
                model=model,
                effort=effort,
            )
        self.db.attempt(self.state, "distilled", distilled)
        row = dict(distilled, start_of_act_url=self.start_url)
        return row, validate_row(row, self.brief, self.route, self.usable)

    def check(self, row):
        # A malformed section path can pass the domain check but fail capture.
        captured = {
            strip_fragment(s[k])[0]
            for s in self.usable
            for k in ("requested_url", "final_url")
        }
        rejected = [
            url
            for url in dict.fromkeys(
                strip_fragment(u)[0] for u in self.discovery_urls
            )
            if url not in captured
        ]
        with self.stage(
            "completeness",
            rejected,
            C.DEFAULT_DISCOVERY_MODEL,
            C.DEFAULT_DISCOVERY_EFFORT,
        ):
            check = self.client.check_statutory_completeness(
                self.state, self.brief, self.route, row, rejected
            )
        self.db.attempt(self.state, "completeness_result", check)
        size = len(self.usable)
        rewindowed_any = False
        grouped = {}
        for url in dict.fromkeys(check["official_urls"]):
            base, frag = strip_fragment(url)
            if is_official_url(self.state, base):
                bucket = grouped.setdefault(base, [])
                if frag:
                    bucket.append(frag)
        for base, frag_hints in grouped.items():
            if self.fetch_count >= C.MAX_CANDIDATE_URLS_PER_STATE:
                break
            tokens = list(dict.fromkeys([*check["expected_cite_tokens"], *frag_hints]))
            if base not in self.attempted:
                if len(self.usable) >= C.MAX_OPERATIVE_SNAPSHOTS_PER_STATE:
                    continue
                self.capture(base, tokens)
            elif base not in self.rewindowed:
                existing_idx = next(
                    (
                        i
                        for i, s in enumerate(self.usable)
                        if is_windowed(s)
                        and base
                        in (
                            strip_fragment(s["requested_url"])[0],
                            strip_fragment(s["final_url"])[0],
                        )
                    ),
                    None,
                )
                if existing_idx is None:
                    continue
                evidence_text = " ".join(s["cleaned_text"] for s in self.usable)
                new_tokens = {
                    token
                    for hint in tokens
                    for token in citation_tokens(hint, evidence_text)
                }
                if not uncovered_sections(new_tokens, self.usable):
                    continue
                self.rewindowed.add(base)
                existing = self.usable[existing_idx]
                old_hash = existing["content_sha256"]
                saved_hints = [
                    h
                    for h in self.db.hints(self.state, self.legacy_key)
                    if any(
                        re.search(p, existing["cleaned_text"], re.IGNORECASE)
                        for p in section_patterns([h])
                    )
                ]
                prior_tokens = [
                    *existing.get("matched_tokens", []),
                    *saved_hints,
                    *citation_tokens(row.get("exact_citation", ""), evidence_text),
                    *tokens,
                ]
                combined_tokens = list(dict.fromkeys(prior_tokens))
                prior_covered = {
                    t
                    for h in [*existing.get("matched_tokens", []), *saved_hints]
                    for t in citation_tokens(h, existing["cleaned_text"])
                }
                snap = self.capture(base, combined_tokens, replace_idx=existing_idx)
                if snap and snap["usability_ok"]:
                    if prior_covered and uncovered_sections(prior_covered, [snap]):
                        self.usable[existing_idx] = existing
                    elif snap["content_sha256"] != old_hash:
                        rewindowed_any = True
        evidence = " ".join(s["cleaned_text"] for s in self.usable)
        expected = {
            token
            for hint in check["expected_cite_tokens"]
            for token in citation_tokens(hint, evidence)
        }
        missing = uncovered_sections(expected, self.usable)
        if missing:
            self.db.attempt(self.state, "missing_sections", sorted(missing))
        return len(self.usable) > size or rewindowed_any

    def process(self):
        outcome = self.prepare()
        if outcome:
            return outcome
        for snap in self.usable:
            self.attempted.update(
                (
                    strip_fragment(snap["requested_url"])[0],
                    strip_fragment(snap["final_url"])[0],
                )
            )
        if self.start_url not in {
            s[k] for s in self.usable for k in ("requested_url", "final_url")
        }:
            self.start_url = self.usable[0]["final_url"]
        if self.capture_only:
            return "captured", {
                "start_of_act_url": self.start_url,
                "operative_section_urls": list(
                    dict.fromkeys(s["final_url"] for s in self.usable)
                ),
            }
        row, errors = self.distill()
        search_first = not self.skip_completeness and any(
            "required core rule missing from captured section" in error
            for error in errors
        )
        expanded = search_first and self.check(row)
        if errors and (not search_first or expanded):
            row, errors = self.distill(
                errors, model=self.flagged[0], effort=self.flagged[1], repair=True
            )
        if errors:
            return "failed_validation", {"issues": errors}
        if not search_first and not self.skip_completeness:
            expanded = self.check(row)
            if expanded:
                row, errors = self.distill()
                if errors:
                    return "failed_validation", {"issues": errors}
        core = {c.name for c in self.brief.columns if c.core}
        flagged = expanded or any(
            c["name"] in core and c["value"] in {"not_in_section", "other", "mixed"}
            for c in row["columns"]
        )
        model, effort = self.flagged if flagged else self.baseline
        outcome = self.judge(row, model, effort)
        if outcome[0] != "failed_judge":
            return outcome
        model, effort = self.flagged
        feedback = [
            "Blind judge repair: correct these issues using only the saved statutes.",
            *outcome[1]["issues"],
        ]
        row, errors = self.distill(feedback, model=model, effort=effort, repair=True)
        if errors:
            return "failed_validation", {"issues": errors}
        return self.judge(row, model, effort, repair=True)

    def judge(self, row, model, effort, *, repair=False):
        with self.stage("judge", model=model, effort=effort, repair=repair):
            judgment = self.client.judge_state(
                self.state, self.brief, row, self.usable, model=model, effort=effort
            )
        self.db.attempt(self.state, "judgment", judgment)
        if judgment["verdict"] == "reject_off_topic" or not judgment["on_topic"]:
            return "rejected_off_topic", {
                "issues": judgment["issues"],
                "consulted_sections": [row["exact_citation"]],
                "consulted_urls": list(
                    dict.fromkeys(s["final_url"] for s in self.usable)
                ),
            }
        checks = ("citations_verified", "quotes_support_claims", "overview_faithful")
        if judgment["verdict"] == "approve" and all(judgment[k] for k in checks):
            return "found", row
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
    *,
    refresh=False,
    skip_completeness=False,
    capture_only=False,
    judge_model=C.DEFAULT_JUDGE_MODEL,
    flagged_judge_model=C.DEFAULT_FLAGGED_JUDGE_MODEL,
    flagged_judge_effort=C.DEFAULT_FLAGGED_JUDGE_EFFORT,
):
    if not capture_only and not isinstance(brief, ResearchBrief):
        raise ValueError("Full survey run requires a ResearchBrief with columns")
    if type(concurrency) is not int or not 1 <= concurrency <= C.MAX_CONCURRENT_STATES:
        raise ValueError(f"concurrency must be 1..{C.MAX_CONCURRENT_STATES}")
    states = list(dict.fromkeys(s.strip().upper() for s in states))
    if not 1 <= len(states) <= max_states <= C.APPROVED_TOTAL_STATE_CAP:
        raise ValueError("Run exceeds approved state cap or is empty")
    if set(states) - load_routes().keys():
        raise ValueError("Unknown state")
    key = brief.checkpoint_key()
    path = Path(db_path)
    dest = Path(output_json).resolve()
    markdown = Path(output_json).with_suffix(".md")
    if markdown.resolve() == dest:
        raise ValueError("JSON and Markdown output paths must differ")
    outputs = {dest, markdown.resolve()}
    if outputs & {
        path.resolve(),
        Path(str(path.resolve()) + "-wal"),
        Path(str(path.resolve()) + "-shm"),
    }:
        raise ValueError("Output must be separate from SQLite")
    with runner_lock(path):
        wall_start = time.monotonic()
        durations = []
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
            db.verify_found_states(capture_only=capture_only)
            client = CodexClient()
            fetcher = SnapshotFetcher(
                snapshots_dir,
                db.capture,
                visible_browser=visible_browser,
                interactive_captcha=interactive_captcha,
            )
            pending = [
                state for state in states if not db.finished(state) or rerun or refresh
            ]

            def run_state(state):
                work = StateWork(
                    state,
                    brief,
                    client,
                    fetcher,
                    db,
                    rerun=rerun,
                    refresh=refresh,
                    skip_completeness=skip_completeness,
                    judge_model=judge_model,
                    flagged_judge_model=flagged_judge_model,
                    flagged_judge_effort=flagged_judge_effort,
                    capture_only=capture_only,
                )
                started = time.monotonic()
                try:
                    with state_deadline(threaded=concurrency > 1):
                        status, result = work.process()
                except HumanSkipped:
                    status, result = (
                        "blocked_needs_browser",
                        {"reason": "Human skipped capture"},
                    )
                except (
                    StateDeadlineExpired,
                    TimeoutError,
                    subprocess.TimeoutExpired,
                ) as exc:
                    status, result = "timeout", {"reason": str(exc)[:500]}
                except Exception as exc:  # noqa: BLE001 - checkpoint an unexpected state failure.
                    status, result = "error", {"reason": str(exc)[:500]}
                if work.meta["cache_status"] == "refreshing":
                    work.usable = work.prior
                    work.meta["cache_status"] = "stale_unreachable"
                elapsed = time.monotonic() - started
                durations.append(elapsed)
                retry = "none"
                if status in {"site_unreachable", "timeout"}:
                    retry = "transient_retryable"
                elif status not in {"found", "captured", "confirmed_absence"}:
                    retry = "correlated_structural"
                if status not in {"found", "captured"} and work.usable:
                    result.setdefault(
                        "consulted_urls",
                        list(dict.fromkeys(snap["final_url"] for snap in work.usable)),
                    )
                work.meta.update(
                    elapsed_s=round(elapsed, 1),
                    retry_class=retry,
                    search_count=work.meta["discover_search_count"]
                    + work.meta["completeness_search_count"],
                    snapshot_ids=[s["sha256"] for s in work.usable],
                )
                db.attempt(state, "metrics", work.meta)
                result = {**result, **work.meta}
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
            db.record_times(
                round(time.monotonic() - wall_start, 3), round(sum(durations), 3)
            )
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
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--skip-completeness", action="store_true")
    parser.add_argument("--capture-only", action="store_true")
    parser.add_argument("--judge-model", default=C.DEFAULT_JUDGE_MODEL)
    parser.add_argument("--flagged-judge-model", default=C.DEFAULT_FLAGGED_JUDGE_MODEL)
    parser.add_argument(
        "--flagged-judge-effort", default=C.DEFAULT_FLAGGED_JUDGE_EFFORT
    )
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
            load_brief_json(
                args.brief_json.read_text(), allow_capture_only=args.capture_only
            )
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
            refresh=args.refresh,
            skip_completeness=args.skip_completeness,
            capture_only=args.capture_only,
            judge_model=args.judge_model,
            flagged_judge_model=args.flagged_judge_model,
            flagged_judge_effort=args.flagged_judge_effort,
        )
    except (OSError, ValidationError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
