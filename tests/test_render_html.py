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
        self.assertNotIn("https://", str(anchor.contents[0].string))
        self.assertIn("cite", anchor["class"])
        self.assertEqual(anchor["target"], "_blank")
        self.assertEqual(anchor["rel"], ["noopener", "noreferrer"])
        self.assertFalse(doc.select(".badge"))
        finding = doc.find(id="proof-WA").select_one(".requirements li span")
        self.assertIn("The captured rule covers remedies only.", str(finding))
        self.assertNotIn("Not stated in captured section", str(finding))

    def test_repeated_rule_keeps_section_and_qualification(self):
        row = self.summary["rows"][0]
        rule = "generally requires all parties’ consent to record a private call."
        row["overview"] = "Washington " + rule
        row["columns"][0]["finding"] = "Section 9.73.030 " + rule + " Exceptions apply."
        html = render_html(self.summary)
        self.assertIn(
            "Section 9.73.030 generally requires all parties’ consent. Exceptions apply.",
            html,
        )
        row["columns"][0]["finding"] = "All parties"
        self.assertIn("All parties generally must consent.", render_html(self.summary))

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
        for word in (
            "un" + "verified",
            "un" + "checked",
            "open_" + "question",
            "settled_" + "status",
        ):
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
        self.assertNotIn("locked classification rules", html.lower())
        self.assertNotIn("mask" + "-image", html)
        self.assertFalse(doc.select("main > section, main table, #queue, #matrix"))
        self.assertTrue(doc.select_one(".workspace > .browse + #profile"))
        self.assertTrue(doc.select_one("#about #file"))
        self.assertTrue(
            doc.find(id="proof-WA").select_one(".topics details .topicBody mark")
        )
        self.assertIsNotNone(doc.select_one("[data-hk-theme-toggle]"))
        self.assertIn(
            "</script>",
            json.loads(doc.select_one("#payload").string)["rows"]["WA"]["search"],
        )
        self.assertIn(
            "Before. <mark>“Private”\n  calls</mark> require consent. After.", html
        )
        self.assertIn("2026-11-29", html)
        self.assertIsNotNone(doc.find(id="proof-WA").select_one("details pre"))
        self.assertFalse(doc.find(id="proof-NM").find_all("mark"))
        self.assertNotIn("Gated / Pending Queue", html)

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
    def test_offline_atlas(self):
        from playwright.sync_api import sync_playwright

        self.summary["brief"]["columns"].append(
            {"name": "criminal_penalty", "allowed_values": ["misdemeanor"]}
        )
        self.summary["rows"][0]["columns"].append(
            {
                "name": "criminal_penalty",
                "value": "misdemeanor",
                "finding": "A violation is a misdemeanor.",
            }
        )
        output, original = self.build_comparison()
        other = json.loads((self.root / "refresh.json").read_text())
        output.write_text(
            render_html(self.summary, bundles=self.bundles, compare=other)
        )
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome")
            page = browser.new_page(offline=True)
            page.set_default_timeout(4000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("requestfailed", lambda request: errors.append(request.url))
            page.on(
                "request",
                lambda request: (
                    errors.append(request.url)
                    if not request.url.startswith("file:")
                    else None
                ),
            )
            page.on(
                "console",
                lambda m: errors.append(m.text) if m.type == "error" else None,
            )
            page.goto(output.as_uri())
            self.assertEqual(errors, [])
            tiles = page.locator("#map > button.tile[type=button]")
            self.assertEqual(set(tiles.all_text_contents()), set(load_routes()))
            self.assertEqual(tiles.count(), 50)
            self.assertEqual(tiles.locator("*").count(), 0)
            self.assertTrue(
                tiles.evaluate_all("bs=>bs.every(b=>b.dataset.code===b.textContent)")
            )
            self.assertEqual(page.locator("svg.shape").count(), 1)
            self.assertEqual(
                page.locator("#profile .pair > h2 + svg.shape path").count(), 1
            )
            self.assertEqual(page.inner_text("#profile h2"), "Washington")
            self.assertEqual(
                page.locator(
                    "#profile .requirements > li.requirement > span > strong"
                ).all_text_contents(),
                ["Consent:", "Criminal penalty:"],
            )
            self.assertIn("</script>", page.inner_text("#profile .answer"))
            page.hover('.tile[data-code="WA"]')
            self.assertIn("All parties", page.inner_text("#tip"))
            page.click("#legend button:has-text('All parties')")
            self.assertEqual(page.locator("#map .quiet").count(), 49)
            page.select_option("#column", "criminal_penalty")
            self.assertIn("Misdemeanor", page.inner_text("#legend"))
            self.assertFalse(page.locator("#map .quiet").count())
            page.click("#listButton")
            self.assertEqual(
                page.locator("#rows .stateRow .legendText .key").count(), 50
            )
            page.fill("#query", "wash")
            page.wait_for_selector("#rows button:only-child")
            page.click("#rows button")
            page.click("#mapButton")
            page.click("#profile summary:text-is('Statutory excerpts')")
            self.assertEqual(
                page.inner_text("#profile .topicBody mark"), "“Private” calls"
            )
            page.click("#profile summary:text-is('Full captured statute text')")
            self.assertIn("After.", page.inner_text("#profile pre"))
            self.assertNotIn("https://", page.inner_text("#profile"))
            self.assertIn("RCW 9.73.030", page.inner_text("#profile .citation a.cite"))
            self.assertEqual(
                page.locator('#profile .citation a.cite use[href="#external"]').count(),
                1,
            )
            page.click("#startCompare")
            page.wait_for_selector("#comparison[open]")
            page.select_option("#right", "NM")
            answers = page.locator(
                "#comparisonBody .comparisonRow:first-child .split .answer"
            )
            self.assertEqual(answers.count(), 2)
            self.assertLess(
                answers.first.bounding_box()["x"], answers.last.bounding_box()["x"]
            )
            self.assertIn("interactive browser", answers.last.inner_text())
            self.assertIn("All parties must agree.", page.inner_text("#comparisonBody"))
            page.keyboard.press("Escape")
            page.wait_for_selector("#comparison", state="hidden")
            page.click("[data-hk-theme-toggle]")
            self.assertEqual(
                page.locator("html").get_attribute("data-hk-theme"), "light"
            )
            page.click('[data-hk-open="about"]')
            changes = page.inner_text("#about #changes")
            for change in (
                "all parties → one party",
                "RCW 9.73.030 → RCW 9.73.060",
                "blocked needs browser → site unreachable",
            ):
                self.assertIn(change, changes)
            page.set_input_files("#file", original)
            page.wait_for_selector("#changes", state="hidden")
            self.assertIn("0 changed states", page.inner_text("#message"))
            page.keyboard.press("Escape")
            page.wait_for_selector("#about", state="hidden")
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_selector("#sheet[open] #profile")
            self.assertEqual(page.inner_text("#sheet h2"), "Washington")
            page.keyboard.press("Escape")
            page.wait_for_selector("#sheet", state="hidden")
            page.click('[data-code="NM"].tile')
            page.wait_for_selector("#sheet[open] #profile")
            self.assertIn("Official sources checked", page.inner_text("#sheetBody"))
            self.assertEqual(page.locator("svg.shape").count(), 1)
            page.keyboard.press("Escape")
            page.wait_for_selector("#sheet", state="hidden")
            self.assertEqual(errors, [])
            browser.close()
