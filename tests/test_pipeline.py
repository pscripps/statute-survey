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

        def distill(state, brief, snapshots, feedback):
            url = snapshots[0]["final_url"]
            row = copy.deepcopy(self.row)
            row.update(start_of_act_url=url, operative_section_urls=[url])
            for column in row["columns"]:
                column["source_url"] = url
            return row

        self.client.discover_state.side_effect = discover
        self.http.side_effect = lambda route, url: response(
            url, 200, BODY + DAMAGES, "text/html"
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
        original = runner.process_state

        def process(state, brief, client, fetcher, db):
            before = worker_deadline.get()
            ready.wait()
            if state == "WA":
                self.assertTrue(prompted.wait(5))
                result = original(state, brief, client, fetcher, db)
                automated.set()
                return result
            result = original(state, brief, client, fetcher, db)
            deadlines.append(worker_deadline.get() - before)
            return result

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
            patch.object(runner, "process_state", side_effect=process),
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
            page.evaluate.return_value = (BODY + DAMAGES, "")
            for status in ["found", "blocked_needs_browser"]:
                self.assertEqual(
                    self.execute(
                        ["GA"], concurrency=3, interactive_captcha=True, rerun=True
                    )["counts"],
                    {status: 1},
                )
            self.assertFalse(launch.call_args.kwargs["headless"])
            page.locator.assert_not_called()
        snapshot = json.loads(next(self.root.glob("snapshots/GA/*.json")).read_text())
        self.assertEqual(
            (snapshot["final_url"], snapshot["cleaned_text"]), (final, BODY + DAMAGES)
        )
        self.client.distill_state.assert_called_once()
        self.client.judge_state.assert_called_once()
        self.http.assert_not_called()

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
        with runner.runner_lock():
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
        original = self.output.read_bytes()
        self.execute(["WA", "GA"])
        self.assertEqual(self.output.read_bytes(), original)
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
            clock.monotonic.side_effect = [10, 11.24, 15, 18.37]
            self.execute(["GA", "WA"])
        summary = json.loads(self.output.read_text())
        self.assertEqual([row["elapsed_s"] for row in summary["rows"]], [1.2, 3.4])
        report = self.output.with_suffix(".md").read_text()
        self.assertIn("Total states: 2", report)
        self.assertIn("Total elapsed seconds: 4.6", report)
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
            ("Colo. Rev. Stat. §§ 18-9-301 to 18-9-305 (2026)", "§ 18-9-305", "2026"),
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

    def test_repair(self):
        """spec: Schema-locked distillation and blind judge #1"""
        invalid = dict(self.row, columns=[])
        self.client.distill_state.side_effect = [invalid, self.row]
        self.assertEqual(self.execute()["counts"], {"found": 1})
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
        self.assertEqual(self.execute()["counts"], {"rejected_off_topic": 1})
        self.client.distill_state.assert_called_once()

    def test_judge_repair(self):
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
            self.client.judge_state.side_effect = [rejected, rejected]
            self.assertEqual(self.execute(rerun=True)["counts"], {"failed_judge": 1})
            self.assertEqual(
                self.client.distill_state.call_args.kwargs["feedback"], [issue]
            )
        corrected = copy.deepcopy(self.row)
        corrected["columns"][1].update(source_url=REMEDY, verbatim_quote=DAMAGES)
        self.client.distill_state.side_effect = [self.row, corrected]
        self.client.judge_state.side_effect = [rejected, JUDGE]
        self.assertEqual(self.execute(rerun=True)["counts"], {"found": 1})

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
        disc.update(
            official_urls=[],
            notes="Official index and statutory title searches found no governing section.",
        )
        self.assertEqual(self.execute()["counts"], {"confirmed_absence": 1})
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
                {"timeout": 9, "blocked_needs_browser": 1},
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
            url, 200, "Penal Code 16.02. " + BODY + DAMAGES, "text/html"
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
            ("AK", "Alaska Stat. §§ 42.20.300–42.20.390", "Sec. 42.20.300. "),
            ("ME", "Me. Rev. Stat. tit. 15, §§ 709–712", "§ 709. Definitions. "),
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
