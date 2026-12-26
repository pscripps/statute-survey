import base64
import hashlib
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
            quote_context("İ. “PRIVATE”\n  Calls & more.", '"private" calls'),
            "İ. <mark>“PRIVATE”\n  Calls</mark> &amp; more.",
        )

    def test_paths_redacted_in_proof_and_payload(self):
        users_prefix = "/" + "Users/"
        urls = [
            "https://app.leg.wa.gov/home/RCW",
            "http://app.leg.wa.gov" + users_prefix + "RCW",
        ]
        self.summary["brief"]["prompt"] = "Read file:///tmp/private.pdf"
        self.summary["rows"][0]["overview"] = (
            users_prefix + "example/private " + " ".join(urls)
        )
        self.summary["rows"][0]["columns"][0]["finding"] = "/home/example/private"
        self.bundles["WA"][0]["cleaned_text"] += " file:///var/private.txt"
        html = render_html(self.summary, bundles=self.bundles)
        for leak in (
            "file://",
            users_prefix + "example",
            "/home/example",
            "private.pdf",
            "private.txt",
        ):
            self.assertNotIn(leak, html)
        payload = json.loads(
            BeautifulSoup(html, "html.parser").select_one("#payload").string
        )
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

    def test_rules_absence_and_omissions(self):
        self.summary["brief"]["columns"][0].update(
            baseline_rule="Classify participant recording.",
            boundary_examples=["Emergency <exception> stays separate."],
        )
        self.summary["rows"][0]["columns"][0].update(
            value="not_in_section",
            finding="The captured rule covers remedies only.",
            verbatim_quote="",
        )
        url = load_routes()["NM"].entry_url
        self.summary["rows"][1].update(
            status="confirmed_absence",
            consulted_urls=[url],
            consulted_sections=[{"citation": "Chapter 12"}],
            evidence=["Only officers are covered."],
            issues=["Outside private recording."],
        )
        html = render_html(self.summary, bundles=self.bundles)
        doc = BeautifulSoup(html, "html.parser")
        self.assertIn("Classify participant recording.", doc.select_one(".rules").text)
        self.assertIn(
            "Emergency <exception> stays separate.", doc.select_one(".rules").text
        )
        self.assertIn("No state statute found", str(doc.select_one("#proof-NM")))
        self.assertIn("Chapter 12", html)
        self.assertIn("Only officers are covered.", html)
        self.assertIn("Outside private recording.", html)
        anchor = doc.find(id="proof-NM").find("a")
        self.assertEqual(anchor["href"], url)
        self.assertEqual(anchor.string, url)
        self.assertEqual(anchor["target"], "_blank")
        self.assertEqual(anchor["rel"], ["noopener", "noreferrer"])
        badge = doc.find(id="proof-WA").find("h3").find_next_sibling("span")
        self.assertEqual(badge.string, "Not stated in captured section")
        self.assertEqual(
            badge.find_next_sibling("p").string,
            "The captured rule covers remedies only.",
        )

    def test_context_expands_to_complete_words(self):
        context = quote_context("before " * 100 + "RULE" + " afterwards" * 100, "RULE")
        left, right = context.split("<mark>RULE</mark>")
        self.assertGreaterEqual(len(left.strip("…")), 280)
        self.assertGreaterEqual(len(right.strip("…")), 320)
        self.assertTrue(left.startswith("…before"))
        self.assertTrue(right.endswith("afterwards…"))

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
        csp = doc.select_one('meta[http-equiv="Content-Security-Policy"]')["content"]
        expected = [
            "'sha256-"
            + base64.b64encode(hashlib.sha256(script.string.encode()).digest()).decode()
            + "'"
            for script in doc.select("script")
        ]
        self.assertIn("script-src " + " ".join(expected) + ";", csp)
        for directive in (
            "default-src",
            "connect-src",
            "base-uri",
            "form-action",
            "object-src",
        ):
            self.assertIn(directive + " 'none'", csp)
        self.assertIn("style-src 'unsafe-inline'", csp)
        self.assertEqual(len(doc.select("#map .tile svg path")), 50)
        self.assertIsNotNone(doc.select_one("[data-hk-theme-toggle]"))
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
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on(
                "console",
                lambda message: (
                    errors.append(message.text) if message.type == "error" else None
                ),
            )
            page.goto(output.as_uri())
            self.assertEqual(errors, [])
            page.click("[data-hk-theme-toggle]")
            self.assertEqual(
                page.locator("html").get_attribute("data-hk-theme"), "light"
            )
            page.click('[data-code="NM"].tile')
            self.assertIn(
                "Consulted & Disregarded Sources / History", page.inner_text("#profile")
            )
            page.fill("#query", "wash")
            page.click("#rows button")
            self.assertIn("All parties must agree.", page.inner_text("#profile"))
            page.click("#mapButton")
            page.set_viewport_size({"width": 390, "height": 844})
            page.click('[data-code="WA"].tile')
            page.wait_for_selector("#sheet[open] #profile")
            page.keyboard.press("Escape")
            page.wait_for_selector("#sheet", state="hidden")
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
            self.assertEqual(errors, [])
            browser.close()
