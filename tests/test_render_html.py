import json
import os
import tempfile
import unittest
from pathlib import Path

from bs4 import BeautifulSoup

from statute_ops.render_html import main, quote_context, render_html
from statute_ops.sources import load_routes


class Reader(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        url = load_routes()["WA"].entry_url
        self.summary = {
            "brief": {
                "topic": "Recording",
                "conduct_scope": "Private calls",
                "columns": [
                    {"name": "consent", "allowed_values": ["one_party", "all_parties"]}
                ],
            },
            "rows": [
                {
                    "state": "WA",
                    "status": "found",
                    "exact_citation": "RCW 9.73.030",
                    "overview": "A </script><script>bad()</script> call.",
                    "columns": [
                        {
                            "name": "consent",
                            "value": "all_parties",
                            "finding": "All parties must agree.",
                            "source_url": url,
                            "verbatim_quote": '"Private" calls',
                        }
                    ],
                },
                {
                    "state": "NM",
                    "status": "blocked_needs_browser",
                    "reason": str(self.root),
                },
            ],
        }
        self.bundles = {
            "WA": [
                {
                    "requested_url": url,
                    "final_url": url,
                    "cleaned_text": "Before. “Private”\n  calls require consent. After.",
                    "captured_at_utc": "2026-11-29",
                    "path": str(self.root),
                }
            ]
        }

    def test_case_insensitive_original_quote_offsets(self):
        self.assertEqual(
            quote_context('İ. “PRIVATE”\n  Calls & more.', '"private" calls'),
            'İ. <mark>“PRIVATE”\n  Calls</mark> &amp; more.',
        )

    def test_paths_redacted_in_proof_and_payload(self):
        users_prefix = "/" + "Users/"
        urls = ["https://app.leg.wa.gov/home/RCW", "http://app.leg.wa.gov" + users_prefix + "RCW"]
        self.summary["brief"]["prompt"] = "Read file:///tmp/private.pdf"
        self.summary["rows"][0]["overview"] = users_prefix + "example/private " + " ".join(urls)
        self.summary["rows"][0]["columns"][0]["finding"] = "/home/example/private"
        self.bundles["WA"][0]["cleaned_text"] += " file:///var/private.txt"
        html = render_html(self.summary, bundles=self.bundles)
        for leak in ("file://", users_prefix + "example", "/home/example", "private.pdf", "private.txt"):
            self.assertNotIn(leak, html)
        payload = json.loads(BeautifulSoup(html, "html.parser").select_one("#payload").string)
        for url in urls:
            self.assertIn(url, payload["rows"]["WA"]["search"])
            self.assertIn(url, html)

    def test_spaced_paths_preserve_prose_and_official_links(self):
        users_prefix = "/" + "Users/"
        row = self.summary["rows"][0]
        row["overview"] = f"See {users_prefix}Jane Doe/secret.pdf under RCW 9.73.030."
        snap = self.bundles["WA"][0]
        snap["cleaned_text"] = "Before file:///home/Jane Doe/My File.pdf after."
        url = "https://app.leg.wa.gov" + users_prefix + "Jane%20Doe/secret.pdf"
        row["columns"][0]["source_url"] = snap["final_url"] = url
        html = render_html(self.summary, bundles=self.bundles)
        self.assertNotIn(" Doe/secret.pdf", html)
        self.assertNotIn("My File.pdf", html)
        proof = BeautifulSoup(html, "html.parser").find(id="proof-WA")
        self.assertIn("See [local path] under RCW 9.73.030.", str(proof))
        self.assertEqual(proof.pre.string, "Before [local path] after.")
        self.assertIsNotNone(proof.find("a", href=url))

    def test_portable_proof(self):
        html = render_html(self.summary, bundles=self.bundles)
        self.assertEqual(html, render_html(self.summary, bundles=self.bundles))
        doc = BeautifulSoup(html, "html.parser")
        self.assertFalse(doc.select("script[src],link,img,iframe"))
        self.assertNotIn("@import", html)
        self.assertNotIn(str(self.root), html)
        self.assertNotIn("/" + "Users" + "/", html)
        for word in ("un" + "verified", "un" + "checked"):
            self.assertNotIn(word, html.lower())
        self.assertEqual(len(doc.select("script")), 2)
        self.assertIn(
            "</script>",
            json.loads(doc.select_one("#payload").string)["rows"]["WA"]["search"],
        )
        self.assertEqual(
            {g["data-state"] for g in doc.select("svg g")}, set(load_routes())
        )
        self.assertIn(
            "Before. <mark>“Private”\n  calls</mark> require consent. After.", html
        )
        self.assertIn("2026-11-29", html)
        self.assertIsNotNone(doc.find(id="proof-WA").find("details").find("pre"))
        self.assertFalse(doc.find(id="proof-NM").find_all(["mark", "a"]))
        self.assertIn("Gated / Pending Queue", html)

    def build_comparison(self):
        other = json.loads(json.dumps(self.summary))
        other["rows"][0]["columns"][0]["value"] = "one_party"
        other["rows"][0]["exact_citation"] = "RCW 9.73.060"
        other["rows"][1]["status"] = "site_unreachable"
        original, comparison, output = (
            self.root / p for p in ("initial.json", "refresh.json", "report.html")
        )
        original.write_text(json.dumps(self.summary))
        comparison.write_text(json.dumps(other))
        main(
            [
                "--summary-json",
                str(original),
                "--compare-json",
                str(comparison),
                "--output-html",
                str(output),
            ]
        )
        return output, original

    def test_compare_cli(self):
        output, _ = self.build_comparison()
        doc = BeautifulSoup(output.read_text(), "html.parser")
        payload = json.loads(doc.select_one("#payload").string)
        self.assertEqual(
            payload["compare"]["WA"],
            {
                "status": "found",
                "citation": "RCW 9.73.060",
                "values": {"consent": "one_party"},
            },
        )
        self.assertEqual(payload["compare"]["NM"]["status"], "site_unreachable")
        self.assertIsNotNone(doc.select_one('input[type=file][accept=".json"]'))

    @unittest.skipUnless(os.getenv("STATUTE_TEST_CHROME"), "Requires installed Chrome")
    def test_offline_comparison_and_queue(self):
        from playwright.sync_api import sync_playwright

        output, original = self.build_comparison()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome")
            page = browser.new_page(offline=True)
            page.set_default_timeout(3000)
            page.goto(output.as_uri())
            self.assertEqual(page.locator("#queue button").count(), 1)
            self.assertIn("New Mexico", page.locator("#queue").inner_text())
            changes = page.locator("#changes tbody").inner_text()
            for change in (
                "all parties → one party",
                "RCW 9.73.030 → RCW 9.73.060",
                "blocked needs browser → site unreachable",
            ):
                self.assertIn(change, changes)
            page.set_input_files("#file", original)
            page.wait_for_selector("#changes", state="hidden")
            self.assertIn("0 changed states", page.locator("#message").inner_text())
            browser.close()
