import copy
import json
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from statute_ops import runner
from statute_ops.intake import ResearchBrief, validate_prompt
from statute_ops.report import format_markdown_report
from statute_ops.sources import load_routes
from statute_ops.validate import compute_schema_drift_warnings, normalize, validate_row
from tests.test_snapshot import response

URL = "https://app.leg.wa.gov/RCW/default.aspx?cite=9.73.030"
REMEDY = URL.replace(".030", ".060")
QUOTE = "Consent of all parties is required."
BODY = (
    "RCW 9.73.030. "
    + QUOTE
    + " The fixture limits the exception to threats of extortion, blackmail, or bodily harm. “Private” includes a person’s call."
)
DAMAGES = "A person may recover damages."
JUDGE = {
    "verdict": "approve",
    "on_topic": True,
    "citations_verified": True,
    "quotes_support_claims": True,
    "overview_faithful": True,
    "issues": [],
}


class Pipeline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "run.db"
        self.output = self.root / "out.json"
        brief = runner.wiretapping().model_dump()
        brief["columns"] = [brief["columns"][0], brief["columns"][-1]]
        self.brief = ResearchBrief(**brief)
        self.client = self.enterContext(
            patch.object(runner, "CodexClient")
        ).return_value
        self.client.check_statutory_completeness.return_value = {
            "official_urls": [],
            "expected_cite_tokens": [],
        }
        self.client.discover_state.return_value = {
            "official_urls": [URL, REMEDY],
            "expected_cite_tokens": ["9.73.030", "9.73.060"],
            "suspected_absence": False,
            "notes": "",
            "start_of_act_url": URL,
        }
        self.row = {
            "exact_citation": "RCW 9.73.030, 9.73.060",
            "start_of_act_url": URL,
            "operative_section_urls": [URL, REMEDY],
            "overview": QUOTE,
            "code_edition": "unknown",
            "columns": [
                {
                    "name": "consent",
                    "value": "all_parties",
                    "finding": QUOTE,
                    "verbatim_quote": QUOTE,
                    "source_url": URL,
                },
                {
                    "name": "civil_remedy",
                    "value": "damages",
                    "finding": DAMAGES,
                    "verbatim_quote": DAMAGES,
                    "source_url": REMEDY,
                },
            ],
        }
        self.client.distill_state.return_value = self.row
        self.client.judge_state.return_value = JUDGE
        texts = {URL: BODY, REMEDY: "RCW 9.73.060. " + (DAMAGES + " ") * 5}
        self.snaps = [
            {
                "requested_url": u,
                "final_url": u,
                "usability_ok": True,
                "cleaned_text": t,
            }
            for u, t in texts.items()
        ]
        self.http = self.enterContext(
            patch(
                "statute_ops.snapshot.SnapshotFetcher._http",
                side_effect=lambda route, url: response(
                    url, 200, texts[url], "text/html"
                ),
            )
        )
        self.browser_patch = patch.object(
            runner.SnapshotFetcher,
            "_browser",
            side_effect=AssertionError("Unexpected browser"),
        )
        self.browser = self.browser_patch.start()
        self.addCleanup(self.browser_patch.stop)
        self.enterContext(redirect_stdout(StringIO()))

    def execute(self, states=("WA",), **kwargs):
        return runner.run_pipeline(
            self.brief, states, self.db, self.root / "snapshots", self.output, **kwargs
        )

    def test_concurrency_limit(self):
        with self.assertRaisesRegex(ValueError, "concurrency"):
            self.execute(concurrency=6, interactive_captcha=True)
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            runner.main(
                [
                    "--concurrency",
                    "6",
                    "--topic-preset",
                    "wiretapping",
                    "--states",
                    "WA",
                    "--db",
                    str(self.db),
                    "--snapshots-dir",
                    str(self.root),
                    "--output-json",
                    str(self.output),
                ]
            )
        self.assertEqual(error.exception.code, 2)
        self.assertFalse(self.db.exists())

    def test_three_concurrent_checkpoints(self):
        states = ["WA", "NY", "TX"]
        rendezvous = threading.Barrier(3, timeout=5)
        discovery = self.client.discover_state.return_value

        def discover(state, brief, route, feedback):
            rendezvous.wait()
            return dict(
                discovery,
                official_urls=[route.entry_url],
                start_of_act_url=route.entry_url,
            )

        def distill(state, brief, snapshots, feedback, **kwargs):
            url = snapshots[0]["final_url"]
            row = copy.deepcopy(self.row)
            row.update(start_of_act_url=url, operative_section_urls=[url])
            for column in row["columns"]:
                column["source_url"] = url
            return row

        self.client.discover_state.side_effect = discover
        self.http.side_effect = lambda route, url: response(
            url, 200, BODY + " RCW 9.73.060. " + DAMAGES, "text/html"
        )
        self.client.distill_state.side_effect = distill
        self.assertEqual(self.execute(states, concurrency=3)["counts"], {"found": 3})
        self.assertEqual(self.execute(states, concurrency=3)["counts"], {"found": 3})
        self.assertEqual(self.client.discover_state.call_count, 3)
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(
                conn.execute("select count(distinct state) from snapshots").fetchone(),
                (3,),
            )

    def test_interactive_workers_share_one_prompt(self):
        from statute_ops.deadline import worker_deadline

        self.browser_patch.stop()
        ready = threading.Barrier(3, timeout=5)
        prompted = threading.Event()
        automated = threading.Event()
        active = threading.Lock()
        deadlines = []
        original = runner.StateWork.process

        def process(work):
            state = work.state
            before = worker_deadline.get()
            ready.wait()
            if state == "WA":
                self.assertTrue(prompted.wait(5))
                result = original(work)
                automated.set()
                return result
            try:
                return original(work)
            finally:
                deadlines.append(worker_deadline.get() - before)

        def answer():
            self.assertTrue(active.acquire(blocking=False))
            try:
                self.assertIsNone(worker_deadline.get())
                prompted.set()
                self.assertTrue(automated.wait(5))
                return "skip"
            finally:
                active.release()

        with (
            patch.object(runner.StateWork, "process", process),
            patch("statute_ops.snapshot.sync_playwright"),
            patch("statute_ops.snapshot.select.select", return_value=([True], [], [])),
            patch("builtins.input", side_effect=answer),
            redirect_stderr(StringIO()),
        ):
            counts = self.execute(
                ["GA", "TN", "WA"], concurrency=3, interactive_captcha=True
            )["counts"]
        self.assertEqual(counts, {"blocked_needs_browser": 2, "found": 1})
        self.assertEqual(len(deadlines), 2)
        self.assertTrue(all(extension > 0 for extension in deadlines))

    def test_human_capture_and_skip(self):
        self.browser_patch.stop()
        entry = load_routes()["GA"].entry_url
        final = entry + "/document/section"
        self.client.discover_state.return_value.update(
            official_urls=[], start_of_act_url=entry
        )
        self.row["operative_section_urls"] = [final]
        for column in self.row["columns"]:
            column["source_url"] = final
        with (
            patch("statute_ops.snapshot.sync_playwright") as playwright,
            patch("statute_ops.snapshot.select.select", return_value=([True], [], [])),
            patch("builtins.input", side_effect=["", "skip"]),
            redirect_stderr(StringIO()),
        ):
            launch = playwright.return_value.__enter__.return_value.chromium.launch
            page = launch.return_value.new_page.return_value
            page.goto.return_value.status = 200
            page.title.return_value = "Fixture"
            page.url = final
            page.evaluate.return_value = (BODY + " RCW 9.73.060. " + DAMAGES, "")
            for status in ["found", "blocked_needs_browser"]:
                self.assertEqual(
                    self.execute(
                        ["GA"], concurrency=3, interactive_captcha=True, refresh=True
                    )["counts"],
                    {status: 1},
                )
            self.assertFalse(launch.call_args.kwargs["headless"])
            page.locator.assert_not_called()
        snapshot = json.loads(next(self.root.glob("snapshots/GA/*.json")).read_text())
        self.assertEqual(
            (snapshot["final_url"], snapshot["cleaned_text"]),
            (final, BODY + " RCW 9.73.060. " + DAMAGES),
        )
        self.client.distill_state.assert_called_once()
        self.client.judge_state.assert_called_once()
        self.http.assert_not_called()
        self.client.discover_state.assert_not_called()

    def test_vague(self):
        """spec: Intake gate #1"""
        self.assertIn("columns", validate_prompt("research wiretapping")[1])
        self.assertTrue(validate_prompt(self.brief.prompt)[0])

    def test_common_law(self):
        """spec: Intake gate #2"""
        self.assertIn(
            "statut", validate_prompt("what do the states say about negligence?")[1]
        )

    def test_single_state(self):
        """spec: Intake gate #3"""
        data = self.brief.model_dump()
        data["prompt"] = "does Washington have a privacy law?"
        with self.assertRaises(ValueError):
            ResearchBrief(**data)
        self.http.assert_not_called()
        self.client.discover_state.assert_not_called()

    def test_cap(self):
        """spec: Hard caps and single-state execution #1"""
        states = sorted(load_routes()) + ["DC"]
        for limit in [50, 51]:
            with self.assertRaisesRegex(ValueError, "cap"):
                self.execute(states, max_states=limit)
        self.assertFalse(self.db.exists())
        self.http.assert_not_called()

    def test_cross_process_lock(self):
        """spec: Hard caps and single-state execution #2"""
        with runner.runner_lock(self.db):
            p = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "statute_ops.runner",
                    "--states",
                    "GA",
                    "--topic-preset",
                    "wiretapping",
                    "--db",
                    str(self.db),
                    "--snapshots-dir",
                    str(self.root),
                    "--output-json",
                    str(self.output),
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("Concurrency lock", p.stderr)
        self.assertFalse(self.db.exists())

    def test_bundle_checkpoint_export_resume(self):
        """spec: Schema-locked distillation and blind judge #3"""
        summary = self.execute(["GA", "WA"])
        self.assertEqual(summary["counts"], {"found": 1, "blocked_needs_browser": 1})
        self.assertEqual(json.loads(self.output.read_text()), summary)
        resumed = self.execute(["WA", "GA"])
        self.assertEqual(resumed["rows"], summary["rows"])
        self.assertEqual(resumed["sum_state_elapsed_s"], 0)
        self.client.judge_state.assert_called_once()
        with closing(sqlite3.connect(self.db)) as conn:
            for path, data in conn.execute("select path,capture from snapshots"):
                self.assertEqual(json.loads(Path(path).read_text()), json.loads(data))
            self.assertEqual(
                conn.execute("select count(*) from snapshots").fetchone()[0], 2
            )
        self.execute(rerun=True)
        self.assertEqual(self.client.judge_state.call_count, 2)

    def test_companion_markdown_and_elapsed_seconds(self):
        with patch("statute_ops.runner.time") as clock:
            clock.monotonic.side_effect = [9, 10, 11.24, 15, 18.37, 19]
            clock.perf_counter.return_value = 1.0
            self.execute(["GA", "WA"])
        summary = json.loads(self.output.read_text())
        self.assertEqual([row["elapsed_s"] for row in summary["rows"]], [1.2, 3.4])
        report = self.output.with_suffix(".md").read_text()
        self.assertIn("Total states: 2", report)
        self.assertIn("Wall-clock seconds (latest run): 10.000", report)
        self.assertIn("Summed state seconds (latest run): 4.610", report)
        self.assertIn("## Found (1)", report)
        self.assertIn(
            "| State | Citation | Consent | Civil remedy | Time (s) |", report
        )
        link = f"[{self.row['exact_citation']}]({URL})"
        self.assertIn(f"| WA | {link} | all_parties | damages | 3.4 |", report)
        self.assertIn("### blocked_needs_browser\n\n- GA", report)
        del summary["rows"][1]["start_of_act_url"]
        self.assertIn(link, format_markdown_report(summary))

    def test_outage_and_mixed_capture_failures(self):
        def capture(route, url):
            status = statuses[0 if url == URL else 1]
            if status == 0:
                raise TimeoutError("Connection timed out")
            return response(
                url,
                status,
                "<del>Cloudflare</del>" if status == 500 else "",
                "text/html",
            )

        self.http.side_effect = capture
        self.browser.side_effect = lambda route, url, tokens: (
            url,
            500,
            "",
            "Unavailable",
        )
        for statuses, expected in [
            ((0, 500), "site_unreachable"),
            ((500, 404), "unusable_source"),
            ((403, 500), "blocked_needs_browser"),
            ((500, 429), "blocked_needs_browser"),
        ]:
            with self.subTest(statuses=statuses):
                self.assertEqual(self.execute(rerun=True)["counts"], {expected: 1})
                if expected == "site_unreachable":
                    self.assertIn(
                        "### site_unreachable (transitory outage, recheck later)\n\n- WA",
                        self.output.with_suffix(".md").read_text(),
                    )
                    for path in (self.root / "snapshots").rglob("*.json"):
                        snap = json.loads(path.read_text())
                        self.assertEqual(snap["fetch_barrier"], "unreachable")
                        self.assertEqual(snap["usability_reason"], "unreachable")
        self.client.distill_state.assert_not_called()

    def test_validation(self):
        """spec: Schema-locked distillation and blind judge #1"""
        for key, value in [
            ("source_url", URL + "&missing"),
            ("source_url", "https://findlaw.com/"),
            ("verbatim_quote", ""),
            ("verbatim_quote", "Some fabricated text"),
            ("value", "invented"),
            ("finding", "word " * 81),
            ("finding", "a—b"),
        ]:
            row = copy.deepcopy(self.row)
            row["columns"][0][key] = value
            with self.subTest(key=key, value=value):
                self.assertTrue(
                    validate_row(row, self.brief, load_routes()["WA"], self.snaps)
                )
        for key, val in [
            ("exact_citation", "RCW 9.73.031"),
            ("columns", self.row["columns"][:1]),
            ("columns", self.row["columns"] * 2),
            ("overview", "word " * 91),
            ("operative_section_urls", [URL, URL + "&absent"]),
        ]:
            self.assertTrue(
                validate_row(
                    dict(self.row, **{key: val}),
                    self.brief,
                    load_routes()["WA"],
                    self.snaps,
                )
            )
        row = copy.deepcopy(self.row)
        row["columns"][0].update(
            verbatim_quote='"Private" includes a person\'s   call.',
            finding="word " * 46,
        )
        self.assertEqual(
            validate_row(row, self.brief, load_routes()["WA"], self.snaps), []
        )

    def test_citation_sections_and_fetched_column_source(self):
        # The remedy column cites a second usable snapshot outside the operative list.
        cases = [
            (
                "720 ILCS 5/14-1, 14-2",
                "Sec. 14-1 and Sec. 14-2",
                "Title 720, chapter 5",
            ),
            ("La. Rev. Stat. §§ 15:1302, 15:1303", "§1302 and §1303", "Title 15"),
            (
                "Colo. Rev. Stat. §§ 18-9-301 to 18-9-305 (2026)",
                "§ 18-9-301, § 18-9-305",
                "2026",
            ),
            ("N.J. Stat. § 2A:156A-2", "§ 156A-2", "Title 2A"),
        ]
        for citation, matching, missing in cases:
            row = dict(self.row, exact_citation=citation, operative_section_urls=[URL])
            for body, expected in [
                (matching, []),
                (missing, ["Citation section missing from saved text"]),
            ]:
                with self.subTest(citation=citation, body=body):
                    self.snaps[0]["cleaned_text"] = body + " " + QUOTE
                    self.assertEqual(
                        validate_row(row, self.brief, load_routes()["WA"], self.snaps),
                        expected,
                    )

    def test_quote_normalization(self):
        for dash in "‐‑‒–":
            self.assertEqual(
                normalize(f"one\u00a0two{dash}par\u200bty"), "one two-party"
            )

    def test_required_rule_search_then_flagged_repair(self):
        consent, remedy = self.brief.columns
        self.assertTrue(consent.require_in_section)
        self.assertFalse(remedy.require_in_section)
        self.assertEqual(len(consent.boundary_examples), 4)
        self.assertIn("of others", consent.boundary_examples[-1])
        self.client.discover_state.return_value["official_urls"] = [REMEDY]
        partial = copy.deepcopy(self.row)
        partial.update(exact_citation="RCW 9.73.060", operative_section_urls=[REMEDY])
        partial["columns"][0].update(
            value="not_in_section",
            verbatim_quote="",
            source_url=REMEDY,
            finding="This section covers damages only.",
        )
        self.client.distill_state.side_effect = [partial, self.row]
        self.client.check_statutory_completeness.return_value.update(
            official_urls=[URL]
        )
        result = self.execute(
            flagged_judge_model="strong", flagged_judge_effort="medium"
        )["rows"][0]
        self.assertEqual(result["status"], "found")
        self.assertEqual(
            [call[0] for call in self.client.method_calls],
            [
                "discover_state",
                "distill_state",
                "check_statutory_completeness",
                "distill_state",
                "judge_state",
            ],
        )
        self.assertEqual(
            result["models"]["distill_repair"], {"model": "strong", "effort": "medium"}
        )
        self.assertEqual(len(self.client.distill_state.call_args.args[2]), 2)
        self.assertEqual(result["models"]["judge"]["model"], "strong")

    def test_required_rule_missing_without_new_evidence(self):
        self.row["columns"][0].update(value="not_in_section", verbatim_quote="")
        error = "consent: required core rule missing from captured section"
        self.assertIn(
            error, validate_row(self.row, self.brief, load_routes()["WA"], self.snaps)
        )
        patchwork = self.brief.model_copy(update={"universality": "patchwork"})
        self.assertEqual(
            validate_row(self.row, patchwork, load_routes()["WA"], self.snaps), []
        )
        result = self.execute()["rows"][0]
        self.assertEqual(result["status"], "failed_validation")
        self.assertEqual(result["issues"], [error])
        self.client.distill_state.assert_called_once()
        self.client.check_statutory_completeness.assert_called_once()
        self.client.judge_state.assert_not_called()
        self.client.reset_mock()
        result = self.execute(rerun=True, skip_completeness=True)["rows"][0]
        self.assertEqual(result["status"], "failed_validation")
        self.client.check_statutory_completeness.assert_not_called()
        self.assertEqual(result["models"]["distill_repair"]["model"], "gpt-6.3-astra")

    def test_universal_absence_requires_independent_official_evidence(self):
        discover = self.client.discover_state
        first = dict(
            discover.return_value,
            official_urls=[],
            suspected_absence=True,
            notes=f"Checked chapter 9.73 at {URL}. Only officer orders apply.",
        )
        second = dict(
            first, notes=f"Title 9 index at {REMEDY} lists no private recording rule."
        )
        blocked = dict(
            first, notes="Chapter 9 search timed out before the official index loaded."
        )
        discover.side_effect = [first, blocked, first, first, first, second]
        self.assertEqual(self.execute()["counts"], {"unusable_source": 1})
        self.assertEqual(self.execute(rerun=True)["counts"], {"unusable_source": 1})
        result = self.execute(rerun=True)["rows"][0]
        self.assertEqual(result["status"], "confirmed_absence")
        self.assertEqual(result["consulted_urls"], [URL, REMEDY])
        self.assertEqual(result["evidence"], [first["notes"], second["notes"]])
        self.client.distill_state.assert_not_called()

    def test_track1_reuses_evidence_but_rejudges(self):
        self.execute()
        legacy = self.brief.model_dump(
            exclude={
                "columns": {"__all__": {"boundary_examples", "require_in_section"}}
            }
        )
        legacy["columns"][0]["baseline_rule"] = "Earlier consent rule."
        key = json.dumps(legacy)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE runs SET brief=?", (key,))
            db.execute("UPDATE state_results SET brief=?", (key,))
        self.client.reset_mock()
        self.http.reset_mock()
        row = self.execute(rerun=True)["rows"][0]
        self.assertEqual(row["cache_status"], "reused_disk")
        self.http.assert_not_called()
        self.client.judge_state.assert_called_once()

    def test_repair(self):
        """spec: Schema-locked distillation and blind judge #1"""
        invalid = dict(self.row, columns=[])
        self.client.distill_state.side_effect = [invalid, self.row]
        self.assertEqual(self.execute()["counts"], {"found": 1})
        self.assertEqual(
            self.client.distill_state.call_args.kwargs["model"], "gpt-6.3-astra"
        )
        feedback = self.client.distill_state.call_args.kwargs["feedback"]
        self.assertIn("Columns must match locked names exactly once", feedback)
        self.client.distill_state.side_effect = [invalid, invalid]
        self.assertEqual(self.execute(rerun=True)["counts"], {"failed_validation": 1})
        self.client.judge_state.assert_called_once()

    def test_off_topic(self):
        """spec: Schema-locked distillation and blind judge #2"""
        off_topic = "A person commits voyeurism by secretly observing another person."
        self.http.side_effect = lambda route, url: response(
            url, 200, "RCW 9.73.030, 9.73.060. " + off_topic * 3, "text/html"
        )
        for col in self.row["columns"]:
            col["verbatim_quote"] = off_topic
        self.client.judge_state.return_value = dict(
            JUDGE,
            verdict="reject_off_topic",
            on_topic=False,
            issues=["Voyeurism governs visual observation, outside interception scope"],
        )
        result = self.execute()["rows"][0]
        self.assertEqual(result["status"], "rejected_off_topic")
        self.assertEqual(result["consulted_urls"], [URL, REMEDY])
        self.client.distill_state.assert_called_once()

    def test_second_judge_rejection_is_final(self):
        """spec: Schema-locked distillation and blind judge #2"""
        for field, issue in [
            (
                "overview_faithful",
                "Threat exception omits extortion, blackmail, or bodily harm",
            ),
            (
                "quotes_support_claims",
                "Definition in civil remedy column does not support damages",
            ),
        ]:
            if field == "overview_faithful":
                self.row["overview"] = "One party may record any threatening call."
            else:
                self.row["overview"] = QUOTE
                self.row["columns"][1].update(
                    source_url=URL, verbatim_quote="“Private” includes a person’s call."
                )
            rejected = dict(
                JUDGE, verdict="reject_unsupported", issues=[issue], **{field: False}
            )
            self.client.judge_state.reset_mock()
            self.client.judge_state.return_value = rejected
            self.assertEqual(self.execute(rerun=True)["counts"], {"failed_judge": 1})
            self.assertEqual(self.client.judge_state.call_count, 2)
            self.assertIn(issue, self.client.distill_state.call_args.kwargs["feedback"])

    def test_no_distill_without_evidence(self):
        """spec: Official-text snapshot capture and usability gate #3"""
        for content, status in [
            (BODY + " may <del>not</del> intercept", "unusable_source"),
            ("Section not found", "unusable_source"),
            ("Be it enacted by the Legislature", "unusable_source"),
            ("CAPTCHA", "blocked_needs_browser"),
        ]:
            self.http.side_effect = lambda route, url, content=content: response(
                url, 200, content, "text/html"
            )
            self.assertEqual(self.execute(rerun=True)["counts"], {status: 1})
        self.client.distill_state.assert_not_called()
        self.browser.assert_not_called()

    def test_discovery_and_absence(self):
        """spec: Schema-locked distillation and blind judge #3"""
        disc = self.client.discover_state.return_value
        disc.update(
            official_urls=["https://findlaw.com/"],
            suspected_absence=True,
            notes="Unofficial result",
        )
        self.assertEqual(self.execute()["counts"], {"unusable_source": 1})
        self.assertEqual(self.client.discover_state.call_count, 2)
        self.brief = ResearchBrief(
            **dict(self.brief.model_dump(), universality="patchwork")
        )
        # Patchwork mode also requires identifiable checked official URLs + explanations.
        disc.update(
            official_urls=[],
            notes="Official index and statutory title searches found no governing section.",
        )
        self.assertEqual(self.execute()["counts"], {"unusable_source": 1})
        first = dict(
            disc,
            official_urls=[],
            suspected_absence=True,
            notes=f"Checked {URL}; no governing statute found.",
        )
        second = dict(
            disc,
            official_urls=[],
            suspected_absence=True,
            notes=f"Checked {REMEDY}; title index lists no applicable provision.",
        )
        self.client.discover_state.side_effect = [first, second]
        summary = self.execute(rerun=True)
        self.assertEqual(summary["counts"], {"confirmed_absence": 1})
        self.assertEqual(summary["rows"][0]["consulted_urls"], [URL, REMEDY])
        self.client.distill_state.assert_not_called()

    def test_schema_drift(self):
        """spec: Schema-locked distillation and blind judge #3"""
        other = copy.deepcopy(self.row)
        other["columns"][0]["value"] = "other"
        rows = [dict(self.row, status="found")] * 4 + [dict(other, status="found")]
        self.assertFalse(compute_schema_drift_warnings(rows, self.brief))
        self.assertTrue(compute_schema_drift_warnings(rows[1:], self.brief))

    def test_interruption_resumes_unfinished_state(self):
        """spec: Hard caps and single-state execution #2"""
        self.client.distill_state.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.execute(["GA", "WA"])
        self.assertEqual(
            json.loads(self.output.read_text())["counts"], {"blocked_needs_browser": 1}
        )
        self.client.distill_state.side_effect = None
        self.assertEqual(
            self.execute(["GA", "WA"])["counts"],
            {"blocked_needs_browser": 1, "found": 1},
        )

    def test_timeout_and_cumulative_cap(self):
        """spec: Hard caps and single-state execution #1"""
        self.client.discover_state.side_effect = runner.StateDeadlineExpired("deadline")
        with patch.object(runner.C, "APPROVED_TOTAL_STATE_CAP", 10):
            self.assertEqual(
                self.execute(
                    ["WA", "TX", "NY", "AL", "GA", "HI", "NJ", "NM", "CO", "WY"],
                    max_states=10,
                )["counts"],
                {"timeout": 8, "blocked_needs_browser": 2},
            )
            with self.assertRaisesRegex(ValueError, "cumulative"):
                self.execute(["IL"], max_states=10)
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("select count(*) from runs").fetchone()[0], 1)

    def test_unfetched_start_url(self):
        row = dict(self.row, start_of_act_url=URL + "&fabricated")
        self.assertIn(
            "Unfetched start_of_act_url",
            validate_row(row, self.brief, load_routes()["WA"], self.snaps),
        )

    def test_capture_failure_retries_discovery(self):
        working = self.client.discover_state.return_value
        failed = URL + "&blocked"
        self.client.discover_state.side_effect = [
            dict(working, official_urls=[failed]),
            dict(working, start_of_act_url=URL + "&unfetched"),
        ]
        original = self.http.side_effect
        self.http.side_effect = lambda route, url: (
            response(url, 403, "Access denied", "text/html")
            if url == failed
            else original(route, url)
        )
        result = self.execute()
        self.assertEqual(result["counts"], {"found": 1})
        self.assertEqual(result["rows"][0]["start_of_act_url"], URL)
        self.assertEqual(self.client.discover_state.call_count, 2)
        feedback = self.client.discover_state.call_args.kwargs["feedback"]
        self.assertIn(failed, feedback)
        self.assertIn("HTTP 403 bot-block", feedback)

    def test_resume_rechecks_snapshot_integrity(self):
        for damage in ("delete", "edit"):
            self.assertEqual(self.execute()["counts"], {"found": 1})
            with closing(sqlite3.connect(self.db)) as conn:
                path = Path(
                    conn.execute(
                        "SELECT path FROM snapshots WHERE run=(SELECT run FROM state_results) LIMIT 1"
                    ).fetchone()[0]
                )
            if damage == "delete":
                path.unlink()
            else:
                data = json.loads(path.read_text())
                data["cleaned_text"] += " altered"
                path.write_text(json.dumps(data))
            self.client.discover_state.reset_mock()
            self.assertEqual(self.execute()["counts"], {"found": 1})
            self.client.discover_state.assert_called_once()

    def test_interrupted_resume_with_missing_evidence(self):
        self.execute()
        next(self.root.rglob("snapshots/WA/*.json")).unlink()
        self.client.discover_state.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.execute()
        self.assertEqual(json.loads(self.output.read_text())["rows"], [])

    def test_interruption_in_wa_excludes_damaged_tx_checkpoint(self):
        tx_url = "https://statutes.capitol.texas.gov/Docs/PE/htm/PE.16.htm"
        self.client.discover_state.return_value.update(
            official_urls=[tx_url],
            start_of_act_url=tx_url,
            expected_cite_tokens=["16.02"],
        )
        self.row.update(
            start_of_act_url=tx_url,
            operative_section_urls=[tx_url],
            exact_citation="Penal Code 16.02",
        )
        for column in self.row["columns"]:
            column["source_url"] = tx_url
        self.http.side_effect = lambda route, url: response(
            url,
            200,
            "Penal Code 16.02. " + BODY + " RCW 9.73.060. " + DAMAGES,
            "text/html",
        )
        self.assertEqual(self.execute(["TX"])["counts"], {"found": 1})
        next(self.root.glob("snapshots/TX/*.json")).unlink()
        self.assertEqual(runner.summarize_db(self.db)["rows"], [])

        def interrupt(*args, **kwargs):
            with closing(sqlite3.connect(self.db)) as conn:
                self.assertIsNone(
                    conn.execute(
                        "SELECT state FROM state_results WHERE state='TX' AND status='found'"
                    ).fetchone()
                )
            raise KeyboardInterrupt

        self.client.discover_state.side_effect = interrupt
        with self.assertRaises(KeyboardInterrupt):
            self.execute(["WA", "TX"])
        self.assertEqual(json.loads(self.output.read_text())["rows"], [])

    def test_state_citation_formats_and_en_dash_ranges(self):
        cases = [
            (
                "AK",
                "Alaska Stat. §§ 42.20.300–42.20.390",
                "Sec. 42.20.300. Sec. 42.20.390. ",
            ),
            ("ME", "Me. Rev. Stat. tit. 15, §§ 709–712", "§ 709. Definitions. § 712. "),
            ("MD", "Md. Code § 10–401", "§ 10-401. Definitions. "),
            ("IA", "Iowa Code § 808B.2 (2026)", "808B.2 Unlawful acts. "),
            ("NH", "RSA 570-A:2", "570-A:2 Interception. "),
            ("OR", "Or. Laws 2025 ch. 12, § 165.540", "165.540 Obtaining contents. "),
            ("PA", "18 Pa.C.S. § 5703", "§ 5703. Interception. "),
            ("VT", "13 V.S.A. § 8101. Definitions", "§ 8101. Definitions. "),
            ("WV", "W. Va. Code § 62-1D-3", "§62-1D-3. Interception. "),
        ]
        routes = load_routes()
        for state, citation, snippet in cases:
            url = f"https://{routes[state].official_domains[0]}/sec"
            row = copy.deepcopy(self.row)
            row.update(
                exact_citation=citation,
                start_of_act_url=url,
                operative_section_urls=[url],
            )
            for col in row["columns"]:
                col["source_url"] = url
            snap = {
                "requested_url": url,
                "final_url": url,
                "usability_ok": True,
                "cleaned_text": snippet + QUOTE + " " + DAMAGES,
            }
            self.assertEqual(
                validate_row(row, self.brief, routes[state], [snap]), [], state
            )
        bad_row = copy.deepcopy(self.row)
        bad_row["exact_citation"] = "Alaska Stat. §§ 99.99.999–99.99.998"
        self.assertIn(
            "Citation section missing from saved text",
            validate_row(bad_row, self.brief, routes["WA"], self.snaps),
        )
        cased = copy.deepcopy(self.row)
        cased["columns"][0]["verbatim_quote"] = QUOTE[0].lower() + QUOTE[1:]
        self.assertEqual(validate_row(cased, self.brief, routes["WA"], self.snaps), [])

    def test_complete_citation_and_hollow_gate(self):
        for citation in (
            "RCW 9.73.030, 9.73.999",
            "RCW 9.73.030–9.73.999",
            "RCW 9.73.999, § 9.73.060",
        ):
            self.assertIn(
                "Citation section missing from saved text",
                validate_row(
                    dict(self.row, exact_citation=citation),
                    self.brief,
                    load_routes()["WA"],
                    self.snaps,
                ),
            )
        self.snaps[0].update(windowed=True, missing_tokens=["9.73.030"])
        self.assertIn(
            "Cited section missing from captured window",
            validate_row(self.row, self.brief, load_routes()["WA"], self.snaps),
        )
        for prose in ("not in snapshot", "text omitted", "absent from the snapshot"):
            self.row["overview"] = prose
            self.assertEqual(
                self.execute(rerun=True)["counts"], {"failed_validation": 1}
            )
        self.client.judge_state.assert_not_called()
        self.client.check_statutory_completeness.assert_not_called()

    def test_abbreviated_hyphen_endpoints(self):
        route = load_routes()["WA"]
        for citation in ("§§ 18-9-301 to -305", "18-9-301, -305"):
            row = dict(self.row, exact_citation=citation)
            snap = self.snaps[0]
            snap["cleaned_text"] = BODY + " § 18-9-301. A fine of $305 applies."
            self.assertIn(
                "Citation section missing from saved text",
                validate_row(row, self.brief, route, self.snaps),
            )
            snap["cleaned_text"] += " § 18-9-305."
            self.assertEqual(validate_row(row, self.brief, route, self.snaps), [])

    def test_omitted_operative_prose(self):
        for phrase in (
            "The snapshot omits the operative text.",
            "The operative section was not captured.",
            "The provision is missing from the saved snapshot.",
            "The capture did not include the relevant section.",
        ):
            with self.subTest(phrase=phrase):
                self.row["columns"][0]["finding"] = phrase
                self.assertIn(
                    "consent: operative text absent",
                    validate_row(self.row, self.brief, load_routes()["WA"], self.snaps),
                )

    def windowed_run(self):
        body = (
            "<p>§ " + BODY[4:] + " See also 9.73.099.</p><p>" + "tail " * 200 + "</p>"
        )
        self.http.side_effect = lambda route, url: response(
            url, 200, body if url == URL else self.snaps[1]["cleaned_text"], "text/html"
        )
        self.enterContext(patch.object(runner.C, "MAX_SECTION_TEXT_CHARS", 400))
        return self.execute()["rows"][0]

    def test_rerun_rejects_cross_reference_in_single_window(self):
        self.client.discover_state.return_value["expected_cite_tokens"].append(
            "9.73.099"
        )
        first = self.windowed_run()
        self.assertEqual(first["status"], "found")
        paths = list(self.root.rglob("snapshots/WA/*.json"))
        before = [path.read_bytes() for path in paths]
        self.row["exact_citation"] += ", 9.73.099"
        result = self.execute(rerun=True)["rows"][0]
        self.assertEqual(result["cache_status"], "reused_disk")
        self.assertEqual(result["status"], "failed_validation")
        self.assertIn("Cited section missing from captured window", result["issues"])
        self.assertEqual(result["snapshot_ids"], first["snapshot_ids"])
        self.assertEqual([path.read_bytes() for path in paths], before)
        self.assertEqual(self.http.call_count, 2)

    def test_legacy_window_marker_and_separate_coverage(self):
        self.snaps[0]["cleaned_text"] = (
            "§ " + BODY[4:] + " See 9.73.099.\n[…]\nOther text"
        )
        self.row["exact_citation"] += ", 9.73.099"
        route = load_routes()["WA"]
        self.assertIn(
            "Cited section missing from captured window",
            validate_row(self.row, self.brief, route, self.snaps),
        )
        self.snaps[1]["cleaned_text"] += " § 9.73.099."
        self.assertEqual(validate_row(self.row, self.brief, route, self.snaps), [])

    def test_existing_window_completeness_gap(self):
        # The new target was not among the hints used to slice the document.
        # Completeness allows one re-window on the windowed URL; when the section
        # is still absent, missing_sections is logged and no wasted re-distill runs.
        self.client.check_statutory_completeness.return_value.update(
            official_urls=[URL], expected_cite_tokens=["9.73.099", "9.73.060"]
        )
        row = self.windowed_run()
        self.assertEqual(row["status"], "found")
        with closing(sqlite3.connect(self.db)) as db:
            (detail,) = db.execute(
                "SELECT detail FROM attempts WHERE stage='missing_sections'"
            ).fetchone()
        self.assertEqual(json.loads(detail), ["9.73.099"])
        self.assertEqual(self.http.call_count, 3)
        self.assertEqual(row["models"]["judge"]["model"], runner.C.DEFAULT_JUDGE_MODEL)

    def test_unattended_gated_refresh_retains_evidence(self):
        entry = load_routes()["GA"].entry_url
        self.row["operative_section_urls"] = [entry]
        for col in self.row["columns"]:
            col["source_url"] = entry
        self.browser.side_effect = None
        self.browser.return_value = (
            entry,
            200,
            "Fixture",
            BODY + " RCW 9.73.060. " + DAMAGES,
        )
        first = self.execute(["GA"], interactive_captcha=True)["rows"][0]
        self.assertEqual(first["status"], "found")
        stale = self.execute(["GA"], refresh=True)["rows"][0]
        self.assertEqual(stale["status"], "blocked_needs_browser")
        self.assertEqual(stale["cache_status"], "stale_unreachable")
        self.assertEqual(stale["snapshot_ids"], first["snapshot_ids"])
        self.browser.assert_called_once()

    def test_companion_repair_routes_clean_result_to_flagged_judge(self):
        typo = "https" + REMEDY
        self.client.discover_state.return_value["official_urls"] = [URL, typo]
        initial = copy.deepcopy(self.row)
        initial.update(exact_citation="RCW 9.73.030", operative_section_urls=[URL])
        initial["columns"][1].update(
            source_url=URL,
            value="not_in_section",
            verbatim_quote="",
            finding="No remedy stated.",
        )
        self.client.distill_state.side_effect = [initial, self.row]
        outside = "https://example.org/section"
        check = self.client.check_statutory_completeness
        check.return_value.update(
            official_urls=[REMEDY, URL, outside],
            expected_cite_tokens=["9.73.060"],
        )
        result = self.execute(
            flagged_judge_model="strong", flagged_judge_effort="medium"
        )["rows"][0]
        self.assertEqual(result["status"], "found")
        check.assert_called_once()
        self.assertEqual(check.call_args.args[-1], [typo])
        self.assertEqual(self.http.call_count, 2)
        self.assertEqual(self.client.distill_state.call_count, 2)
        self.client.judge_state.assert_called_once()
        self.assertEqual(
            self.client.judge_state.call_args.kwargs,
            {"model": "strong", "effort": "medium"},
        )
        self.assertNotIn(outside, str(self.client.judge_state.call_args))
        self.assertNotIn(outside, str(self.client.distill_state.call_args))
        self.assertNotIn(outside, self.output.with_suffix(".md").read_text())

    def test_malformed_official_path_survives_disk_reuse(self):
        bad = URL + "/bad-path"
        self.client.discover_state.return_value["official_urls"].append(bad)
        original = self.http.side_effect
        self.http.side_effect = lambda route, url: (
            response(url, 404, "Section not found", "text/html")
            if url == bad
            else original(route, url)
        )
        for rerun in (False, True):
            self.assertEqual(self.execute(rerun=rerun)["counts"], {"found": 1})
            self.assertEqual(
                self.client.check_statutory_completeness.call_args.args[-1], [bad]
            )
        self.assertEqual(self.http.call_count, 3)

    def test_single_judge_routing(self):
        check = self.client.check_statutory_completeness
        for consent, expected in [
            ("all_parties", "basic"),
            ("other", "strong"),
            ("mixed", "strong"),
            ("one_party", "basic"),
        ]:
            self.row["columns"][0]["value"] = consent
            self.client.reset_mock()
            result = self.execute(
                rerun=True, judge_model="basic", flagged_judge_model="strong"
            )["rows"][0]
            self.assertEqual(result["models"]["judge"]["model"], expected)
            check.assert_called_once()
            self.client.judge_state.assert_called_once()
        self.client.reset_mock()
        row = self.execute(rerun=True, skip_completeness=True)["rows"][0]
        self.assertEqual(row["models"]["judge"]["model"], runner.C.DEFAULT_JUDGE_MODEL)
        check.assert_not_called()
        self.client.judge_state.assert_called_once()

    def test_noncore_other_keeps_baseline_judge(self):
        self.brief = self.brief.model_copy(
            update={
                "columns": [
                    self.brief.columns[0],
                    self.brief.columns[1].model_copy(update={"core": False}),
                ]
            }
        )
        self.row["columns"][1]["value"] = "other"
        row = self.execute(judge_model="basic", flagged_judge_model="strong")["rows"][0]
        self.assertEqual(row["models"]["judge"]["model"], "basic")
        self.client.judge_state.assert_called_once()

    def test_companion_cap_and_failed_search(self):
        self.http.side_effect = lambda route, url: response(
            url, 200, BODY + " RCW 9.73.060. " + DAMAGES, "text/html"
        )
        check = self.client.check_statutory_completeness
        check.return_value["official_urls"] = [URL + str(i) for i in range(5)]
        row = self.execute()["rows"][0]
        self.assertEqual(len(row["snapshot_ids"]), 5)
        self.assertEqual(row["status"], "found")
        self.assertEqual(self.http.call_count, 5)
        self.client.reset_mock()
        check.side_effect = runner.SearchlessDiscoveryError("No completed web search")
        row = self.execute(rerun=True)["rows"][0]
        check.assert_called_once()
        self.assertNotEqual(row["status"], "found")
        self.client.judge_state.assert_not_called()

    def test_refresh_after_skip_and_legacy_export(self):
        self.execute(skip_completeness=True)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(
                "UPDATE state_results SET result=json_patch(result, ?)",
                (
                    json.dumps(
                        {
                            "settled_status": "unchecked",
                            "open_question_flags": [{"summary": "obsolete"}],
                        }
                    ),
                ),
            )
        for options in ({}, {"refresh": True, "skip_completeness": True}):
            self.execute(**options)
            for path in (self.output, self.output.with_suffix(".md")):
                self.assertNotRegex(
                    path.read_text().lower(),
                    "settled|open.question|obsolete|unchecked|unverified|_completeness_done",
                )
        self.client.check_statutory_completeness.assert_not_called()
        self.assertEqual(
            self.execute(refresh=True)["rows"][0]["cache_status"], "refreshed"
        )
        for _ in range(2):
            self.assertEqual(
                self.execute(refresh=True)["rows"][0]["cache_status"], "unchanged"
            )
        self.client.check_statutory_completeness.assert_called_once()

    def test_reuse_refresh_and_stale(self):
        first = self.execute()["rows"][0]
        self.http.reset_mock()
        self.client.reset_mock()
        reused = self.execute(rerun=True)["rows"][0]
        self.assertEqual(reused["snapshot_ids"], first["snapshot_ids"])
        self.assertEqual(reused["cache_status"], "reused_disk")
        self.http.assert_not_called()
        self.client.discover_state.assert_not_called()
        self.client.distill_state.assert_called_once()
        self.client.reset_mock()
        original = self.http.side_effect
        self.http.side_effect = lambda route, url: response(
            url, 200, original(route, url).text.replace(" ", "  "), "text/html"
        )
        unchanged = self.execute(refresh=True)["rows"][0]
        self.assertEqual(unchanged["cache_status"], "unchanged")
        self.assertNotEqual(unchanged["snapshot_ids"], first["snapshot_ids"])
        self.assertFalse(self.client.method_calls)
        self.http.side_effect = lambda route, url: response(
            url, 200, original(route, url).text + " Revised text.", "text/html"
        )
        changed = self.execute(refresh=True)["rows"][0]
        self.assertEqual(changed["cache_status"], "refreshed")
        self.client.judge_state.assert_called_once()
        self.client.discover_state.assert_not_called()
        self.http.side_effect = lambda route, url: response(url, 500, "", "text/html")
        stale = self.execute(refresh=True)["rows"][0]
        self.assertEqual(stale["snapshot_ids"], changed["snapshot_ids"])
        self.assertEqual(stale["cache_status"], "stale_unreachable")
        self.assertEqual(stale["retry_class"], "transient_retryable")
        self.assertNotEqual(stale["status"], "found")
        self.client.judge_state.assert_called_once()
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(
                db.execute(
                    "select count(distinct content_sha256) from snapshots where json_extract(capture,'$.usability_ok')=1"
                ).fetchone()[0],
                4,
            )
            metrics = json.loads(
                db.execute(
                    "select detail from attempts where stage='metrics' order by id desc"
                ).fetchone()[0]
            )
            for key in (
                "discover_s",
                "fetch_s",
                "distill_s",
                "completeness_s",
                "judge_s",
                "models",
                "retry_class",
                "completeness_calls",
                "discover_search_count",
            ):
                self.assertEqual(stale[key], metrics[key])

    def test_startup_verifies_once_and_lock_is_per_directory(self):
        from statute_ops import db

        self.execute()
        with (
            runner.runner_lock(self.db),
            runner.runner_lock(self.root / "separate" / "run.db"),
            self.assertRaisesRegex(ValueError, "Concurrency"),
            runner.runner_lock(self.root / "another.db"),
        ):
            self.fail()
        survey = db.SurveyDB(self.db)
        self.addCleanup(survey.conn.close)
        survey.start(self.brief.model_dump_json(), ["WA"])
        with patch.object(db, "verified_bundle", wraps=db.verified_bundle) as verify:
            survey.verify_found_states()
            self.assertTrue(survey.finished("WA"))
            self.assertTrue(survey.finished("WA"))
            verify.assert_called_once()

    def test_gated_entry_once_with_saved_hint(self):
        entry = load_routes()["TN"].entry_url
        self.execute(["TN"])
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(
                "insert into attempts(run,state,stage,detail) values (1,'TN','discovery_result',?)",
                (json.dumps({"expected_cite_tokens": ["39-13-601"]}),),
            )
        self.browser.side_effect = None
        self.browser.return_value = (
            entry,
            200,
            "",
            "Verify you are human",
            "lexis-captcha",
        )
        self.execute(["TN"], rerun=True, interactive_captcha=True)
        self.browser.assert_called_once_with(
            load_routes()["TN"], entry, ["39-13-601"], human=True
        )
        self.client.discover_state.assert_not_called()

    def test_legacy_four_table_migration_and_changed_brief(self):
        first = self.execute()["rows"][0]
        legacy = self.brief.model_dump_json(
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
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("ALTER TABLE runs DROP COLUMN wall_elapsed_s")
            db.execute("ALTER TABLE runs DROP COLUMN sum_state_elapsed_s")
            db.execute("ALTER TABLE snapshots DROP COLUMN content_sha256")
            db.execute("UPDATE runs SET brief=?", (legacy,))
            db.execute(
                "UPDATE state_results SET brief=?,result=json_remove(result,'$.snapshot_ids')",
                (legacy,),
            )
        old = runner.summarize_db(self.db)
        self.assertIsNone(old["wall_elapsed_s"])
        self.assertEqual(old["rows"][0]["exact_citation"], first["exact_citation"])
        self.client.reset_mock()
        result = self.execute(refresh=True)["rows"][0]
        self.assertEqual(result["cache_status"], "refreshed")
        self.assertEqual(result["exact_citation"], first["exact_citation"])
        self.client.discover_state.assert_not_called()
        self.client.judge_state.assert_called_once()
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(
                {
                    r[0]
                    for r in db.execute(
                        "select name from sqlite_master where type='table'"
                    )
                },
                {"runs", "attempts", "snapshots", "state_results"},
            )
            self.assertEqual(db.execute("pragma integrity_check").fetchone(), ("ok",))

    def test_partial_refresh_timeout_preserves_whole_bundle(self):
        first = self.execute()["rows"][0]
        original = self.http.side_effect

        def interrupted(route, url):
            if url == REMEDY:
                raise runner.StateDeadlineExpired("state deadline")
            return original(route, url)

        self.http.side_effect = interrupted
        row = self.execute(refresh=True)["rows"][0]
        self.assertEqual(row["cache_status"], "stale_unreachable")
        self.assertEqual(row["snapshot_ids"], first["snapshot_ids"])
        self.assertEqual(row["status"], "timeout")
        self.http.side_effect = original
        self.assertEqual(self.execute(refresh=True)["counts"], {"found": 1})

    def test_cli_options(self):
        with patch.object(runner, "run_pipeline") as run:
            runner.main(
                [
                    "--topic-preset",
                    "wiretapping",
                    "--states",
                    "WA",
                    "--db",
                    str(self.db),
                    "--snapshots-dir",
                    str(self.root),
                    "--output-json",
                    str(self.output),
                    "--skip-completeness",
                    "--refresh",
                    "--judge-model",
                    "basic",
                    "--flagged-judge-model",
                    "strong",
                    "--flagged-judge-effort",
                    "medium",
                ]
            )
        self.assertEqual(
            run.call_args.kwargs,
            {
                "refresh": True,
                "skip_completeness": True,
                "capture_only": False,
                "judge_model": "basic",
                "flagged_judge_model": "strong",
                "flagged_judge_effort": "medium",
            },
        )

    def test_actual_search_event_counts_across_calls(self):
        from statute_ops.codex_client import CodexClient

        outputs = iter(
            [
                self.client.discover_state.return_value,
                self.row,
                self.client.check_statutory_completeness.return_value,
                JUDGE,
            ]
        )

        def invoke(cmd, **kwargs):
            out = next(outputs)
            Path(cmd[cmd.index("-o") + 1]).write_text(json.dumps(out))
            count = 2 if "notes" in out else 1 if "official_urls" in out else 0
            self.assertEqual("--search" in cmd, bool(count))
            event = {
                "type": "item.completed",
                "item": {"type": "web_search", "query": "fixture search"},
            }
            return subprocess.CompletedProcess(
                cmd, 0, stdout=(json.dumps(event) + "\n") * count
            )

        with (
            patch.object(runner, "CodexClient", CodexClient),
            patch("subprocess.run", side_effect=invoke),
        ):
            row = self.execute()["rows"][0]
        self.assertEqual(row["status"], "found")
        self.assertEqual(row["search_count"], 3)
        self.assertEqual(row["discover_search_count"], 2)
        self.assertEqual(row["completeness_search_count"], 1)
        self.assertEqual(row["completeness_calls"], 1)

    def test_five_portals_skip_discovery(self):
        states = ["AR", "GA", "MS", "TN", "NM"]
        self.assertEqual(self.execute(states)["counts"], {"blocked_needs_browser": 5})
        self.client.discover_state.assert_not_called()
        self.http.assert_not_called()
        self.browser.assert_not_called()
        route = load_routes()["NM"]
        self.browser.side_effect = None
        self.browser.return_value = (
            route.entry_url,
            200,
            "",
            "Verify you are human",
            "bot-block",
        )
        self.execute(["NM"], rerun=True, interactive_captcha=True)
        self.browser.assert_called_once_with(route, route.entry_url, [], human=True)
        self.client.discover_state.assert_not_called()

    def test_flagged_repair_and_final_review(self):
        issue = "Preserve the limits on the threat exception"
        self.client.judge_state.side_effect = [
            dict(JUDGE, overview_faithful=False, issues=[issue]),
            JUDGE,
        ]
        repaired = dict(self.row, overview="All parties must consent.")
        self.client.distill_state.side_effect = [self.row, repaired]
        result = self.execute(flagged_judge_effort="medium")["rows"][0]
        self.assertEqual(result["status"], "found")
        self.assertEqual(result["overview"], repaired["overview"])
        for stage, initial in (
            ("distill", runner.C.DEFAULT_DISTILL_MODEL),
            ("judge", runner.C.DEFAULT_JUDGE_MODEL),
        ):
            self.assertEqual(result[stage + "_calls"], 2)
            self.assertEqual(result["models"][stage]["model"], initial)
            self.assertEqual(
                result["models"][stage + "_repair"],
                {"model": "gpt-6.3-astra", "effort": "medium"},
            )
        for method in (self.client.distill_state, self.client.judge_state):
            self.assertEqual(method.call_count, 2)
            self.assertEqual(method.call_args.kwargs["model"], "gpt-6.3-astra")
            self.assertEqual(method.call_args.kwargs["effort"], "medium")
        self.assertIn(issue, self.client.distill_state.call_args.kwargs["feedback"])
        self.client.check_statutory_completeness.assert_called_once()

    def test_invalid_judge_repair_stops_before_review(self):
        self.client.judge_state.return_value = dict(
            JUDGE, quotes_support_claims=False, issues=["Wrong quote"]
        )
        self.client.distill_state.side_effect = [self.row, dict(self.row, columns=[])]
        self.assertEqual(self.execute()["counts"], {"failed_validation": 1})
        self.client.judge_state.assert_called_once()
        self.assertEqual(self.client.distill_state.call_count, 2)

    def test_repair_can_be_off_topic(self):
        self.client.judge_state.side_effect = [
            dict(JUDGE, citations_verified=False),
            dict(JUDGE, on_topic=False),
        ]
        self.assertEqual(self.execute()["counts"], {"rejected_off_topic": 1})
        self.assertEqual(self.client.distill_state.call_count, 2)

    def test_no_auto_html_export_and_standalone_cli_evidence(self):
        from statute_ops.render_html import main

        self.execute(["WA", "NM"])
        self.assertFalse(self.output.with_suffix(".html").exists())
        rendered = []
        for flag, path in [
            ("--db", self.db),
            ("--snapshots-dir", self.root / "snapshots"),
        ]:
            other = self.root / "reader.html"
            main(
                [
                    "--summary-json",
                    str(self.output),
                    "--output-html",
                    str(other),
                    flag,
                    str(path),
                ]
            )
            html = other.read_text()
            self.assertIn("RCW 9.73.030. <mark>" + QUOTE + "</mark> The fixture", html)
            self.assertEqual(html.count("Full captured statute text"), 2)
            self.assertIn("Captured ", html)
            rendered.append(html)
        self.assertEqual(rendered[0], rendered[1])
