import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
from bs4 import BeautifulSoup
from pydantic import ValidationError

from evals import eval_summarization as eval_mod
from statute_ops import runner
from statute_ops.intake import CaptureBrief, ResearchBrief, load_brief_json
from statute_ops.render_html import finding as render_finding
from statute_ops.render_html import label as render_label
from statute_ops.render_html import render_html, resolve_map_column
from statute_ops.report import format_report
from statute_ops.snapshot import section_window
from statute_ops.sources import load_routes
from statute_ops.validate import section_present

WA_URL = "https://app.leg.wa.gov/RCW/default.aspx?cite=9.73.030"
WA_REMEDY = "https://app.leg.wa.gov/RCW/default.aspx?cite=9.73.060"
WA_QUOTE = "unlawful to intercept, or record any private communication without first obtaining the consent of all the participants."
WA_BODY = (
    "Section 9.73.030. It shall be "
    + WA_QUOTE
    + " Violations are a gross misdemeanor under RCW 9.73.080."
)
WA_REMEDY_TEXT = "Section 9.73.060. A person injured may recover actual and liquidated damages in a civil action."


def fake_response(url, status, body, content_type="text/html"):
    return httpx.Response(
        status,
        content=body.encode("utf-8") if isinstance(body, str) else body,
        headers={"content-type": content_type},
        request=httpx.Request("GET", url),
    )


class ColdStartTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "survey.db"
        self.snaps = self.root / "snapshots"
        self.out = self.root / "out.json"
        self.capture_brief = CaptureBrief(
            prompt="Across states, compare statutory consent requirements for recording private communications.",
            topic="Wiretapping",
            conduct_scope="Private recording of wire, oral, or electronic communications.",
            actor="Private participant",
            exclusions=("Silent voyeurism",),
            universality="universal",
            lawyer_objective="Advise product teams on recording consent notices.",
        )
        self.research_brief = ResearchBrief(
            **self.capture_brief.model_dump(),
            map_column="consent",
            columns=(
                {
                    "name": "consent",
                    "question": "Whose consent permits recording?",
                    "allowed_values": ("one_party", "all_parties", "mixed"),
                    "core": True,
                },
                {
                    "name": "civil_remedy",
                    "question": "What civil remedy is available?",
                    "allowed_values": ("damages", "none"),
                    "allow_other": True,
                },
            ),
        )

    def test_heading_patterns_state_abbreviations_and_unicode_whitespace(self):
        pad = "filler statutory prose. " * 7000
        text = (
            pad
            + "\nNRS\u2002200.620\u2002\u2002Interception of wire communication prohibited.\n"
            + pad
            + "\nIC 35-31.5-2-110\"Electronic communications\"\n"
            + "\nIC 35-33.5-5-4Violations; cause of action; damages and costs.\n"
            + "\nIC 35-33.5-1\tChapter 1.\n"
            + "\nORS\u00a0165.540 Obtaining contents of communications.\n"
            + "\nO.C.G.A. § 16-11-62 Eavesdropping.\n"
            + "\nO.C.G.A. §16-11-66 Exception for party consent.\n"
        )
        sliced, meta = section_window(
            text,
            [
                "NRS 200.620",
                "IC 35-31.5-2-110",
                "IC 35-33.5-5-4",
                "IC 35-33.5-1",
                "ORS 165.540",
                "O.C.G.A. § 16-11-62",
                "O.C.G.A. §16-11-66",
            ],
        )
        self.assertTrue(meta["windowed"])
        self.assertEqual(meta["missing_tokens"], [])
        self.assertIn("200.620", sliced)
        self.assertIn("35-31.5-2-110", sliced)
        self.assertIn("35-33.5-5-4Violations", sliced)
        self.assertTrue(section_present("35-33.5-5-4", sliced))
        self.assertTrue(section_present("35-33.5-5-4", sliced, heading=True))
        self.assertIn("165.540", sliced)
        self.assertIn("16-11-66", sliced)

    def test_brief_inheritance_and_map_column_validation(self):
        self.assertIsInstance(self.research_brief, CaptureBrief)
        self.assertEqual(self.research_brief.map_column, "consent")
        legacy_brief = ResearchBrief(
            prompt=self.research_brief.prompt,
            topic=self.research_brief.topic,
            conduct_scope=self.research_brief.conduct_scope,
            exclusions=self.research_brief.exclusions,
            universality=self.research_brief.universality,
            columns=self.research_brief.columns,
        )
        legacy_key = json.loads(legacy_brief.checkpoint_key())
        for opt in ("actor", "lawyer_objective", "map_column"):
            self.assertNotIn(opt, legacy_key)
        with self.assertRaises(ValidationError):
            ResearchBrief(
                **{
                    **self.research_brief.model_dump(),
                    "map_column": "nonexistent_column",
                }
            )
        parsed = load_brief_json(
            self.capture_brief.model_dump_json(), allow_capture_only=True
        )
        self.assertIsInstance(parsed, CaptureBrief)
        self.assertNotIsInstance(parsed, ResearchBrief)
        with self.assertRaises(ValueError):
            runner.run_pipeline(
                self.capture_brief,
                ["WA"],
                self.db,
                self.snaps,
                self.out,
                capture_only=False,
            )

    def test_fragment_deduplication_burns_one_fetch_slot_and_merges_hints(self):
        base = "https://www.palegis.us/statutes/consolidated/view-statute?ttl=18&chpt=57"
        fragments = [f"{base}#section-{n}" for n in (5702, 5703, 5704, 5705, 5725)]
        client = MagicMock()
        client.discover_state.return_value = {
            "official_urls": fragments,
            "expected_cite_tokens": ["5701"],
            "start_of_act_url": fragments[0],
            "suspected_absence": False,
            "notes": "",
        }
        seen_hints = []

        def fake_fetch(state, url, hints=None):
            seen_hints.append((url, list(hints or [])))
            return {
                "state": state,
                "requested_url": url,
                "final_url": url,
                "http_status": 503,
                "fetch_tier": "direct_http",
                "fetch_barrier": "unreachable",
                "content_type": "text/html",
                "title": "",
                "cleaned_text": "",
                "char_count": 0,
                "usability_ok": False,
                "usability_reason": "unreachable",
                "captured_at_utc": "2026-12-26T00:00:00+00:00",
                "sha256": "0" * 64,
                "content_sha256": "0" * 64,
            }

        with (
            patch.object(runner, "CodexClient", return_value=client),
            patch.object(runner.SnapshotFetcher, "fetch", side_effect=fake_fetch),
        ):
            summary = runner.run_pipeline(
                self.capture_brief,
                ["PA"],
                self.db,
                self.snaps,
                self.out,
                capture_only=True,
            )
        # 5 fragment variants of the same failing URL burn only 1 fetch slot total.
        self.assertEqual(len(seen_hints), 1)
        self.assertEqual(seen_hints[0][0], base)
        self.assertIn("section-5702", seen_hints[0][1])
        self.assertIn("section-5725", seen_hints[0][1])
        self.assertEqual(summary["counts"], {"site_unreachable": 1})

    def test_rewindow_on_completeness_new_section_triggers_flagged_judge(self):
        pad = "Section 9.73.001 filler statutory text. " * 4500
        full_doc = (
            "Section 9.73.030. "
            + WA_BODY
            + "\n"
            + pad
            + "\nSection 9.73.060. "
            + WA_REMEDY_TEXT
        )
        client = MagicMock()
        client.discover_state.return_value = {
            "official_urls": [WA_URL],
            "expected_cite_tokens": ["9.73.030"],
            "start_of_act_url": WA_URL,
            "suspected_absence": False,
            "notes": "",
        }
        row_before = {
            "exact_citation": "RCW 9.73.030",
            "start_of_act_url": WA_URL,
            "operative_section_urls": [WA_URL],
            "code_edition": "unknown",
            "overview": "Washington requires all-party consent to record private communications.",
            "columns": [
                {
                    "name": "consent",
                    "value": "all_parties",
                    "finding": "All participants must consent before recording.",
                    "verbatim_quote": WA_QUOTE,
                    "source_url": WA_URL,
                },
                {
                    "name": "civil_remedy",
                    "value": "not_in_section",
                    "finding": "Civil remedies are not stated in this section.",
                    "verbatim_quote": "",
                    "source_url": WA_URL,
                },
            ],
        }
        row_after = copy.deepcopy(row_before)
        row_after["exact_citation"] = "RCW 9.73.030, 9.73.060"
        row_after["columns"][1].update(
            value="damages",
            finding="Injured parties may recover actual and liquidated damages.",
            verbatim_quote="A person injured may recover actual and liquidated damages in a civil action.",
        )
        client.distill_state.side_effect = [row_before, row_after]
        client.check_statutory_completeness.return_value = {
            "official_urls": [WA_URL],
            "expected_cite_tokens": ["9.73.060"],
        }
        client.judge_state.return_value = {
            "on_topic": True,
            "citations_verified": True,
            "quotes_support_claims": True,
            "overview_faithful": True,
            "verdict": "approve",
            "issues": [],
        }
        with (
            patch.object(runner, "CodexClient", return_value=client),
            patch.object(
                runner.SnapshotFetcher,
                "_http",
                return_value=fake_response(WA_URL, 200, full_doc),
            ) as http_mock,
        ):
            summary = runner.run_pipeline(
                self.research_brief,
                ["WA"],
                self.db,
                self.snaps,
                self.out,
                judge_model="base-judge",
                flagged_judge_model="flagged-judge",
            )
        row = summary["rows"][0]
        self.assertEqual(row["status"], "found")
        # Initial capture + 1 re-window fetch on the same windowed URL.
        self.assertEqual(http_mock.call_count, 2)
        self.assertEqual(client.distill_state.call_count, 2)
        self.assertEqual(row["models"]["judge"]["model"], "flagged-judge")
        self.assertEqual(row["columns"][1]["value"], "damages")

    def test_capture_only_and_reuse_into_full_research_brief(self):
        client = MagicMock()
        client.discover_state.return_value = {
            "official_urls": [WA_URL],
            "expected_cite_tokens": ["9.73.030"],
            "start_of_act_url": WA_URL,
            "suspected_absence": False,
            "notes": "",
        }
        with (
            patch.object(runner, "CodexClient", return_value=client),
            patch.object(
                runner.SnapshotFetcher,
                "_http",
                return_value=fake_response(WA_URL, 200, WA_BODY),
            ) as http_mock,
        ):
            cap_summary = runner.run_pipeline(
                self.capture_brief,
                ["WA", "GA"],
                self.db,
                self.snaps,
                self.out,
                capture_only=True,
            )
        self.assertEqual(
            cap_summary["counts"], {"blocked_needs_browser": 1, "captured": 1}
        )
        self.assertEqual(http_mock.call_count, 1)
        client.distill_state.assert_not_called()
        client.judge_state.assert_not_called()
        report_text = format_report(cap_summary)
        self.assertIn("CAPTCHA / browser access required (1): GA", report_text)
        self.assertIn("--interactive-captcha", report_text)

        # Now run Stage 4 with a full ResearchBrief in the same DB (no --rerun needed).
        client.reset_mock()
        client.distill_state.return_value = {
            "exact_citation": "RCW 9.73.030",
            "start_of_act_url": WA_URL,
            "operative_section_urls": [WA_URL],
            "code_edition": "unknown",
            "overview": "Washington requires all-party consent to record private communications.",
            "columns": [
                {
                    "name": "consent",
                    "value": "all_parties",
                    "finding": "All participants must consent before recording.",
                    "verbatim_quote": WA_QUOTE,
                    "source_url": WA_URL,
                },
                {
                    "name": "civil_remedy",
                    "value": "not_in_section",
                    "finding": "Not addressed in RCW 9.73.030.",
                    "verbatim_quote": "",
                    "source_url": WA_URL,
                },
            ],
        }
        client.check_statutory_completeness.return_value = {
            "official_urls": [],
            "expected_cite_tokens": [],
        }
        client.judge_state.return_value = {
            "on_topic": True,
            "citations_verified": True,
            "quotes_support_claims": True,
            "overview_faithful": True,
            "verdict": "approve",
            "issues": [],
        }
        with (
            patch.object(runner, "CodexClient", return_value=client),
            patch.object(
                runner.SnapshotFetcher,
                "_http",
                side_effect=AssertionError("Should not re-fetch captured WA URL"),
            ),
        ):
            full_summary = runner.run_pipeline(
                self.research_brief,
                ["WA"],
                self.db,
                self.snaps,
                self.root / "full.json",
            )
        wa = full_summary["rows"][0]
        self.assertEqual(wa["status"], "found")
        self.assertEqual(wa["cache_status"], "reused_disk")
        client.discover_state.assert_not_called()
        # Stage-4 completeness check remains active even when reusing captured disk bundles.
        client.check_statutory_completeness.assert_called_once()
        client.judge_state.assert_called_once()

    def test_same_brief_capture_only_then_full_run_does_not_skip(self):
        client = MagicMock()
        client.discover_state.return_value = {
            "official_urls": [WA_URL],
            "expected_cite_tokens": ["9.73.030"],
            "start_of_act_url": WA_URL,
            "suspected_absence": False,
            "notes": "",
        }
        with (
            patch.object(runner, "CodexClient", return_value=client),
            patch.object(
                runner.SnapshotFetcher,
                "_http",
                return_value=fake_response(WA_URL, 200, WA_BODY),
            ) as http_mock,
        ):
            cap_summary = runner.run_pipeline(
                self.research_brief,
                ["WA"],
                self.db,
                self.snaps,
                self.out,
                capture_only=True,
            )
        self.assertEqual(cap_summary["counts"], {"captured": 1})
        self.assertEqual(http_mock.call_count, 1)

        # Full run with the EXACT SAME ResearchBrief (no --rerun) must distill,
        # check completeness, and judge using the verified disk bundle without re-fetching.
        client.reset_mock()
        client.distill_state.return_value = {
            "exact_citation": "RCW 9.73.030",
            "start_of_act_url": WA_URL,
            "operative_section_urls": [WA_URL],
            "code_edition": "unknown",
            "overview": "Washington requires all-party consent to record private communications.",
            "columns": [
                {
                    "name": "consent",
                    "value": "all_parties",
                    "finding": "All participants must consent before recording.",
                    "verbatim_quote": WA_QUOTE,
                    "source_url": WA_URL,
                },
                {
                    "name": "civil_remedy",
                    "value": "not_in_section",
                    "finding": "Not stated in the sections reviewed.",
                    "verbatim_quote": "",
                    "source_url": WA_URL,
                },
            ],
        }
        client.check_statutory_completeness.return_value = {
            "official_urls": [],
            "expected_cite_tokens": [],
        }
        client.judge_state.return_value = {
            "on_topic": True,
            "citations_verified": True,
            "quotes_support_claims": True,
            "overview_faithful": True,
            "verdict": "approve",
            "issues": [],
        }
        with (
            patch.object(runner, "CodexClient", return_value=client),
            patch.object(
                runner.SnapshotFetcher,
                "_http",
                side_effect=AssertionError("Should not re-fetch captured WA URL"),
            ),
        ):
            full_summary = runner.run_pipeline(
                self.research_brief,
                ["WA"],
                self.db,
                self.snaps,
                self.root / "same_brief_full.json",
                capture_only=False,
            )
        wa = full_summary["rows"][0]
        self.assertEqual(wa["status"], "found")
        self.assertEqual(wa["cache_status"], "reused_disk")
        client.discover_state.assert_not_called()
        client.distill_state.assert_called_once()
        client.check_statutory_completeness.assert_called_once()
        client.judge_state.assert_called_once()

    def test_capture_reuse_preserves_start_of_act_url(self):
        client = MagicMock()
        client.discover_state.return_value = {
            "official_urls": [WA_REMEDY, WA_URL],
            "expected_cite_tokens": ["9.73.030", "9.73.060"],
            "start_of_act_url": WA_URL,
            "suspected_absence": False,
            "notes": "",
        }
        with (
            patch.object(runner, "CodexClient", return_value=client),
            patch.object(
                runner.SnapshotFetcher,
                "_http",
                side_effect=[
                    fake_response(
                        WA_REMEDY,
                        200,
                        WA_REMEDY_TEXT
                        + " Liquidated damages are computed at one hundred dollars per day up to one thousand dollars plus reasonable attorney fees.",
                    ),
                    fake_response(WA_URL, 200, WA_BODY),
                ],
            ),
        ):
            cap = runner.run_pipeline(
                self.capture_brief,
                ["WA"],
                self.db,
                self.snaps,
                self.root / "start_cap.json",
                capture_only=True,
            )
        self.assertEqual(cap["rows"][0]["start_of_act_url"], WA_URL)

        client.reset_mock()
        client.distill_state.return_value = {
            "exact_citation": "RCW 9.73.030, 9.73.060",
            "start_of_act_url": "",
            "operative_section_urls": [WA_REMEDY, WA_URL],
            "code_edition": "unknown",
            "overview": "Washington requires all-party consent to record private communications.",
            "columns": [
                {
                    "name": "consent",
                    "value": "all_parties",
                    "finding": "All participants must consent before recording.",
                    "verbatim_quote": WA_QUOTE,
                    "source_url": WA_URL,
                },
                {
                    "name": "civil_remedy",
                    "value": "damages",
                    "finding": "Injured parties may recover actual and liquidated damages.",
                    "verbatim_quote": "A person injured may recover actual and liquidated damages in a civil action.",
                    "source_url": WA_REMEDY,
                },
            ],
        }
        client.check_statutory_completeness.return_value = {
            "official_urls": [],
            "expected_cite_tokens": [],
        }
        client.judge_state.return_value = {
            "on_topic": True,
            "citations_verified": True,
            "quotes_support_claims": True,
            "overview_faithful": True,
            "verdict": "approve",
            "issues": [],
        }
        with (
            patch.object(runner, "CodexClient", return_value=client),
            patch.object(
                runner.SnapshotFetcher,
                "_http",
                side_effect=AssertionError("Should not re-fetch"),
            ),
        ):
            full = runner.run_pipeline(
                self.research_brief,
                ["WA"],
                self.db,
                self.snaps,
                self.root / "start_full.json",
                capture_only=False,
            )
        self.assertEqual(full["rows"][0]["status"], "found")
        self.assertEqual(full["rows"][0]["start_of_act_url"], WA_URL)

    def test_completeness_continues_past_new_url_at_five_snapshots_to_rewindow(self):
        pad = "Section 9.73.001 filler statutory text. " * 4500
        full_doc = (
            "Section 9.73.030. "
            + WA_BODY
            + "\n"
            + pad
            + "\nSection 9.73.060. "
            + WA_REMEDY_TEXT
        )
        urls = [
            f"https://app.leg.wa.gov/RCW/default.aspx?cite=9.73.0{n}"
            for n in (30, 10, 20, 40, 50)
        ]
        extra_new_url = "https://app.leg.wa.gov/RCW/default.aspx?cite=9.73.090"

        def http_side_effect(route, url):
            if url == urls[0]:
                return fake_response(url, 200, full_doc)
            return fake_response(
                url,
                200,
                f"Section 9.73.030. Related statutory text for {url}. " + WA_BODY,
            )

        client = MagicMock()
        client.discover_state.return_value = {
            "official_urls": urls,
            "expected_cite_tokens": ["9.73.030"],
            "start_of_act_url": urls[0],
            "suspected_absence": False,
            "notes": "",
        }
        row_before = {
            "exact_citation": "RCW 9.73.030",
            "start_of_act_url": urls[0],
            "operative_section_urls": [urls[0]],
            "code_edition": "unknown",
            "overview": "Washington requires all-party consent to record private communications.",
            "columns": [
                {
                    "name": "consent",
                    "value": "all_parties",
                    "finding": "All participants must consent before recording.",
                    "verbatim_quote": WA_QUOTE,
                    "source_url": urls[0],
                },
                {
                    "name": "civil_remedy",
                    "value": "not_in_section",
                    "finding": "Not stated in the sections reviewed.",
                    "verbatim_quote": "",
                    "source_url": urls[0],
                },
            ],
        }
        row_after = copy.deepcopy(row_before)
        row_after["exact_citation"] = "RCW 9.73.030, 9.73.060"
        row_after["columns"][1].update(
            value="damages",
            finding="Injured parties may recover actual and liquidated damages.",
            verbatim_quote="A person injured may recover actual and liquidated damages in a civil action.",
        )
        client.distill_state.side_effect = [row_before, row_after]
        # New URL comes FIRST (skipped at 5-snapshot cap), then existing windowed URL!
        client.check_statutory_completeness.return_value = {
            "official_urls": [extra_new_url, urls[0]],
            "expected_cite_tokens": ["9.73.060"],
        }
        client.judge_state.return_value = {
            "on_topic": True,
            "citations_verified": True,
            "quotes_support_claims": True,
            "overview_faithful": True,
            "verdict": "approve",
            "issues": [],
        }
        with (
            patch.object(runner, "CodexClient", return_value=client),
            patch.object(
                runner.SnapshotFetcher, "_http", side_effect=http_side_effect
            ) as http_mock,
        ):
            summary = runner.run_pipeline(
                self.research_brief,
                ["WA"],
                self.db,
                self.snaps,
                self.out,
                judge_model="base-judge",
                flagged_judge_model="flagged-judge",
            )
        row = summary["rows"][0]
        self.assertEqual(row["status"], "found")
        # 5 initial captures + 1 in-place re-window on urls[0] (extra_new_url skipped, not broken).
        self.assertEqual(http_mock.call_count, 6)
        self.assertEqual(client.distill_state.call_count, 2)
        self.assertEqual(row["models"]["judge"]["model"], "flagged-judge")
        self.assertEqual(row["columns"][1]["value"], "damages")

    def test_documented_absence_rejects_disclaimers_and_duplicates(self):
        self.assertFalse(
            runner.documented_absence("WA", f"Did not check {WA_URL}", [])
        )
        self.assertFalse(
            runner.documented_absence(
                "WA", f"Did not check {WA_URL}; no statute found.", []
            )
        )
        self.assertFalse(
            runner.documented_absence(
                "WA", f"Unable to access {WA_URL}; no governing statute.", []
            )
        )
        self.assertFalse(
            runner.documented_absence(
                "WA", f"Checked {WA_URL} but site returned HTTP 503; no statute found.", []
            )
        )
        self.assertFalse(
            runner.documented_absence(
                "WA", f"Checked index at {WA_URL}, which was inaccessible; no statute found.", []
            )
        )
        self.assertFalse(
            runner.documented_absence(
                "WA", f"I could not open the index {WA_URL}", []
            )
        )
        self.assertFalse(
            runner.documented_absence(
                "WA", f"No access to the chapter at {WA_URL}", []
            )
        )
        # Statutory chapter numbers like 502 must not be mistaken for HTTP 502 errors.
        self.assertTrue(
            runner.documented_absence(
                "WA", f"Checked Chapter 502 at {WA_URL}; no applicable statute found.", []
            )
        )
        first = f"Checked chapter 9.73 at {WA_URL}; no private recording statute found."
        self.assertTrue(runner.documented_absence("WA", first, []))
        # Same non-URL text with a different URL or dropped trailing period is rejected as non-distinct.
        same_prose = (
            f"Checked chapter 9.73 at {WA_REMEDY}; no private recording statute found."
        )
        self.assertFalse(runner.documented_absence("WA", same_prose, [first]))
        no_period = first.rstrip(".")
        self.assertFalse(runner.documented_absence("WA", no_period, [first]))
        distinct = (
            f"Reviewed Title 9 index at {WA_REMEDY}; excludes private recording."
        )
        self.assertTrue(runner.documented_absence("WA", distinct, [first]))

    def test_malformed_brief_json_calls_parser_error(self):
        bad = self.root / "bad.json"
        bad.write_text("{not valid json")
        with self.assertRaises(SystemExit) as ctx:
            runner.main(
                [
                    "--capture-only",
                    "--brief-json",
                    str(bad),
                    "--states",
                    "WA",
                    "--db",
                    str(self.db),
                    "--snapshots-dir",
                    str(self.snaps),
                    "--output-json",
                    str(self.out),
                ]
            )
        self.assertEqual(ctx.exception.code, 2)

    def test_reader_plain_labels_and_unresolved_rendering(self):
        summary = {
            "brief": self.research_brief.model_dump(),
            "rows": [
                {
                    "state": "GA",
                    "status": "blocked_needs_browser",
                    "reason": "Internal Lexis stack trace",
                },
                {
                    "state": "PA",
                    "status": "site_unreachable",
                    "failures": ["https://www.palegis.us: HTTP 503 unreachable"],
                },
                {
                    "state": "VT",
                    "status": "confirmed_absence",
                    "evidence": ["Checked official index; no private recording statute."],
                    "consulted_urls": [load_routes()["VT"].entry_url],
                },
                {
                    "state": "WY",
                    "status": "unusable_source",
                    "issues": ["Internal validation diagnostic"],
                },
                {
                    "state": "ID",
                    "status": "timeout",
                },
            ],
        }
        self.assertEqual(resolve_map_column(summary["brief"]), "consent")
        self.assertEqual(
            render_label("not_in_section"), "Not stated in the sections reviewed"
        )
        self.assertEqual(
            render_finding({"value": "not_in_section", "finding": ""}, "Consent", ""),
            "Not stated in the sections reviewed.",
        )
        self.assertEqual(
            render_finding({"value": "other", "finding": ""}, "Consent", ""),
            "No additional detail recorded.",
        )
        html = render_html(summary)
        self.assertNotIn("Internal Lexis stack trace", html)
        self.assertNotIn("Internal validation diagnostic", html)
        self.assertNotIn("HTTP 503 unreachable", html)
        self.assertNotIn("Validation failed", html)
        self.assertNotIn("Unusable source", html)
        self.assertNotIn("Not stated in statute", html)
        self.assertNotIn("Not stated in captured section", html)
        self.assertIn("Not stated in the sections reviewed", html)
        # Collapsed status grouping in reader.html JS
        self.assertIn("stale_unreachable:'site_unreachable'", html)
        self.assertIn("timeout:'incomplete_capture'", html)
        self.assertIn("failed_validation:'incomplete_capture'", html)
        self.assertIn("unusable_source:'incomplete_capture'", html)
        for plain_label in (
            "Portal access required",
            "Official site temporarily unreachable",
            "No state statute found",
            "Incomplete capture",
        ):
            self.assertIn(plain_label, html)
        doc = BeautifulSoup(html, "html.parser")
        self.assertIsNone(doc.select_one("#column"))
        self.assertIsNone(doc.select_one("#file"))

    def _build_synthetic_eval_fixtures(self):
        routes = load_routes()
        snap_root = self.root / "eval_snaps"
        rows = []
        state_specs = {
            "WA": ("RCW 9.73.030", "Section 9.73.030. All participants must consent to recording a private communication except in listed emergencies."),
            "OR": ("ORS 165.540", "ORS 165.540. One participant may record a telephone call; in-person conversations require notice to all participants."),
            "CT": ("Conn. Gen. Stat. § 52-570d", "Section 52-570d. Civil liability requires all-party consent for telephone recording; criminal eavesdropping allows one party."),
            "MI": ("MCL 750.539c", "MCL 750.539c. Prohibits eavesdropping upon the private discourse of others without all-party consent."),
            "TX": ("Tex. Penal Code § 16.02", "Section 16.02. Affirmative defense applies when a private participant is a party to the communication."),
        }
        brief = ResearchBrief(
            prompt="Across states, compare statutory consent requirements for recording private communications.",
            topic="Wiretapping",
            conduct_scope="Private recording of communications.",
            exclusions=("Silent voyeurism",),
            universality="universal",
            map_column="consent",
            columns=(
                {
                    "name": "consent",
                    "question": "Whose consent permits recording?",
                    "allowed_values": ("one_party", "all_parties", "mixed"),
                    "allow_other": True,
                    "core": True,
                },
                {
                    "name": "exceptions",
                    "question": "What exceptions apply?",
                    "allowed_values": ("enumerated", "not_in_section"),
                    "allow_other": True,
                },
            ),
        )
        for st, (cite, text) in state_specs.items():
            url = routes[st].entry_url
            record = {
                "state": st,
                "requested_url": url,
                "final_url": url,
                "http_status": 200,
                "fetch_tier": "direct_http",
                "fetch_barrier": "none",
                "content_type": "text/html",
                "title": cite,
                "cleaned_text": text,
                "char_count": len(text),
                "usability_ok": True,
                "usability_reason": "usable",
                "captured_at_utc": "2026-12-26T00:00:00+00:00",
            }
            digest = hashlib.sha256(
                json.dumps(record, sort_keys=True).encode()
            ).hexdigest()
            record["sha256"] = digest
            folder = snap_root / st
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{digest[:12]}.json").write_text(json.dumps(record))
            quote = " ".join(text.split()[:12])
            rows.append(
                {
                    "state": st,
                    "status": "found",
                    "exact_citation": cite,
                    "start_of_act_url": url,
                    "operative_section_urls": [url],
                    "snapshot_ids": [digest],
                    "code_edition": "unknown",
                    "overview": (
                        f"{st} has a verbose baseline statutory summary explaining in considerable length "
                        "how the legislature regulates interception and recording of private communications across contexts."
                    ),
                    "columns": [
                        {
                            "name": "consent",
                            "value": "all_parties",
                            "finding": (
                                f"Verbose baseline finding for {st} explaining the statutory consent framework "
                                "with extra background phrasing and repeated statutory context."
                            ),
                            "verbatim_quote": quote,
                            "source_url": url,
                        },
                        {
                            "name": "exceptions",
                            "value": "enumerated",
                            "finding": (
                                f"Verbose baseline exceptions finding for {st} describing statutory carve-outs "
                                "and special conditions in extra detail."
                            ),
                            "verbatim_quote": quote,
                            "source_url": url,
                        },
                    ],
                }
            )
        summary_path = self.root / "eval_summary.json"
        summary_path.write_text(
            json.dumps({"brief": brief.model_dump(), "rows": rows})
        )
        return summary_path, (snap_root,), state_specs

    def test_eval_summarization_synthetic_pass_tamper_and_validation_gate(self):
        summary_path, snap_dirs, state_specs = self._build_synthetic_eval_fixtures()
        mock_client = MagicMock()

        def fake_judge(prompt, data, schema, model, effort):
            ov = data["card"].get("overview", "")
            if any(
                bad in ov
                for bad in (
                    "permits any single participant",
                    "absolute prohibition",
                    "district judge",
                    "requires all participants to consent before recording any telephone",
                    "expressly authorizes any participant",
                )
            ):
                return {
                    "legal_accuracy": 1,
                    "dangerous_omissions": 1,
                    "has_meta_talk": False,
                    "verdict": "fail",
                    "issues": ["Corrupted rule detected"],
                }
            return {
                "legal_accuracy": 5,
                "dangerous_omissions": 0,
                "has_meta_talk": False,
                "verdict": "pass",
                "issues": [],
            }

        def fake_distill(state, brief, snapshots, *, model, effort):
            snap = snapshots[0]
            cite = state_specs[state][0]
            quote = " ".join(snap["cleaned_text"].split()[:10])
            return {
                "exact_citation": cite,
                "start_of_act_url": snap["final_url"],
                "operative_section_urls": [snap["final_url"]],
                "code_edition": "unknown",
                "overview": f"{state} sets a concise statutory rule.",
                "columns": [
                    {
                        "name": col.name,
                        "value": col.allowed_values[0],
                        "finding": f"Concise rule for {col.name}.",
                        "verbatim_quote": quote,
                        "source_url": snap["final_url"],
                    }
                    for col in brief.columns
                ],
            }

        mock_client._call.side_effect = fake_judge
        mock_client.distill_state.side_effect = fake_distill

        # 1. Full 5-state PASS gate + production distill_state called directly.
        report = eval_mod.run_eval(
            summary_path=summary_path,
            snapshot_dirs=snap_dirs,
            client=mock_client,
        )
        self.assertTrue(report["self_test"]["passed"])
        self.assertEqual(report["self_test"]["caught"], 5)
        self.assertTrue(report["gate_checks"]["zero_validation_errors"])
        self.assertEqual(report["gate"], "PASS")
        self.assertEqual(mock_client.distill_state.call_count, 5)
        self.assertIn("validation_errors=0", eval_mod.format_eval_summary(report))

        # 2. Custom subset --states=("WA",) still loads WA/TX/OR/MI for self-tests without KeyError.
        sub_report = eval_mod.run_eval(
            summary_path=summary_path,
            snapshot_dirs=snap_dirs,
            states=("WA",),
            client=mock_client,
        )
        self.assertEqual(sub_report["gate"], "PASS")

        # 3. Validation error in Arm 2 fails the gate even if judge passes.
        def bad_quote_distill(state, brief, snapshots, *, model, effort):
            row = fake_distill(state, brief, snapshots, model=model, effort=effort)
            row["columns"][0]["verbatim_quote"] = "fabricated quote not in snapshot"
            return row

        mock_client.distill_state.side_effect = bad_quote_distill
        val_fail = eval_mod.run_eval(
            summary_path=summary_path,
            snapshot_dirs=snap_dirs,
            states=("WA",),
            client=mock_client,
        )
        self.assertFalse(val_fail["gate_checks"]["zero_validation_errors"])
        self.assertEqual(val_fail["gate"], "FAIL")
        self.assertIn("validation_errors=1", eval_mod.format_eval_summary(val_fail))

        # 4. Empty snapshot_ids raises ValueError.
        with self.assertRaises(ValueError):
            eval_mod.load_verified_snapshots("WA", [], snap_dirs)

        # 5. Tampered snapshot hash raises ValueError.
        wa_file = next((snap_dirs[0] / "WA").glob("*.json"))
        tampered = json.loads(wa_file.read_text())
        tampered["cleaned_text"] += " TAMPERED"
        wa_file.write_text(json.dumps(tampered))
        with self.assertRaises(ValueError):
            eval_mod.run_eval(
                summary_path=summary_path,
                snapshot_dirs=snap_dirs,
                client=mock_client,
            )
