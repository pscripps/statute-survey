import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from statute_ops.constants import MAX_SECTION_TEXT_CHARS
from statute_ops.snapshot import SnapshotFetcher, pdf_text, validate_snapshot_text
from statute_ops.sources import is_official_url, load_routes

NY = "https://legislation.nysenate.gov/pdf/laws/PEN250.05"
NY_TEXT = (
    "N.Y. PL § 250.05 Eavesdropping. A person is guilty of eavesdropping when he unlawfully engages "
    "in wiretapping, mechanical overhearing of a conversation, or intercepting or accessing of an electronic "
    "communication. Eavesdropping is a class E felony."
)
TX = "https://statutes.capitol.texas.gov/Docs/PE/htm/PE.16.htm"
TX_SHELL = ("Texas Constitution and Statutes Navigation Search Help " * 26)[:1354]
TX_TEXT = (
    "Sec. 16.02. "
    + "Fixture statutory paragraph governing interception of communications. " * 3
)


def response(url, status, content, mime):
    return httpx.Response(
        status,
        request=httpx.Request("GET", url),
        content=content,
        headers={"content-type": mime},
    )


class Snapshots(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.fetcher = SnapshotFetcher(self.root)
        self.http = self.enterContext(patch.object(self.fetcher, "_http"))
        self.browser = self.enterContext(patch.object(self.fetcher, "_browser"))

    def test_shell_and_403(self):
        """spec: Official-text snapshot capture and usability gate #1"""
        self.assertEqual(len(TX_SHELL), 1354)
        for status in [200, 403]:
            self.http.return_value = response(TX, status, TX_SHELL, "text/html")
            self.browser.return_value = TX, 200, "Penal Code", TX_TEXT
            s = self.fetcher.fetch("TX", TX, ["16.02"])
            self.assertTrue(s["usability_ok"])
            self.assertEqual(s["fetch_tier"], "live_browser")
            self.assertEqual(
                {
                    k: v
                    for k, v in s.items()
                    if k
                    not in {
                        "content_sha256",
                        "windowed",
                        "matched_tokens",
                        "missing_tokens",
                    }
                },
                json.loads(
                    (self.root / "TX" / (s["sha256"][:12] + ".json")).read_text()
                ),
            )
        self.assertEqual(len(list(self.root.rglob("*.json"))), 4)

    def test_alison_definitions_hydration(self):
        fixtures = Path(__file__).parent / "fixtures"
        url = "https://alison.legislature.state.al.us/code-of-alabama?section=13A-11-30"
        for phase, expected in [
            ("partial", (False, "navigation-only")),
            ("loaded", (True, "usable")),
        ]:
            with self.subTest(phase=phase):
                text = (fixtures / f"alison_13a_11_30_{phase}.txt").read_text()
                self.assertEqual(
                    validate_snapshot_text(200, text, url, ["13A-11-30"]), expected
                )

    def test_short_pdf(self):
        """spec: Official-text snapshot capture and usability gate #2"""
        # Produce an actual text PDF locally. Exercise the installed extractor.
        import fitz

        with fitz.open() as doc:
            page = doc.new_page()
            page.insert_textbox((20, 20, 500, 300), NY_TEXT)
            body = doc.tobytes()
        self.http.return_value = response(NY, 200, body, "application/octet-stream")
        s = self.fetcher.fetch("NY", NY, ["250.05"])
        self.assertTrue(s["usability_ok"], s)
        self.assertEqual(len(NY_TEXT), 248)
        self.assertEqual(" ".join(s["cleaned_text"].split()), NY_TEXT)
        self.assertEqual(s["fetch_tier"], "official_pdf")
        self.browser.assert_not_called()

    def test_pdf_cleanup_before_section_matching(self):
        url = load_routes()["KS"].entry_url
        body = "21-6101. Breach of privacy. " + "Statutory text. " * 15
        raw = "\ufeff" + body + "\nCASE ANNOTATIONS\nSee K.S.A. 22-2513."
        snap = self.fetcher._save(
            "KS", url, url, 200, "official_pdf", "application/pdf", "", raw,
            ["21-6101", "22-2513"],
        )
        self.assertEqual(snap["fetch_tier"], "official_pdf")
        self.assertEqual(snap["cleaned_text"], body.strip())
        self.assertEqual(snap["missing_tokens"], ["22-2513"])

    def test_short_pdf_with_full_citations(self):
        self.assertEqual(len(NY_TEXT), 248)
        self.assertEqual(
            validate_snapshot_text(
                200, NY_TEXT, NY, expected_cite_tokens=["PEN § 250.05", "PEN § 250.00"]
            ),
            (True, "usable"),
        )
        self.assertEqual(
            validate_snapshot_text(200, NY_TEXT, NY, ["PEN § 250.0"]),
            (False, "missing expected section"),
        )

    def test_title_pdf_cleanup(self):
        """spec: Official-text snapshot capture and usability gate #2"""
        url = "https://wyoleg.gov/statutes/compress/title07.pdf"
        full = (
            "Title preface " * 50000
            + "Section 7-3-601. Target provision. "
            + "remaining paragraphs " * 5000
        )
        paths = []

        def extractor(cmd, **kwargs):
            paths.append(Path(cmd[-2]))
            self.assertTrue(paths[-1].exists())
            return subprocess.CompletedProcess(cmd, 0, stdout=full.encode())

        self.http.return_value = response(url, 200, b"%PDF", "application/pdf")
        with patch("statute_ops.snapshot.subprocess.run", side_effect=extractor):
            s = self.fetcher.fetch("WY", url, ["Wyo. Stat. § 7-3-601"])
        self.assertTrue(s["usability_ok"])
        self.assertIn("Target provision", s["cleaned_text"])
        self.assertLessEqual(s["char_count"], MAX_SECTION_TEXT_CHARS)
        self.assertFalse(paths[0].parent.exists())

        def fail(cmd, **kwargs):
            paths.append(Path(cmd[-2]))
            raise subprocess.CalledProcessError(1, cmd)

        with (
            patch("statute_ops.snapshot.subprocess.run", side_effect=fail),
            self.assertRaises(subprocess.CalledProcessError),
        ):
            pdf_text(b"broken")
        self.assertFalse(paths[-1].parent.exists())

    def test_walls_bills_soft404(self):
        """spec: Official-text snapshot capture and usability gate #3"""
        for bad in (
            "Be it enacted by the Legislature",
            "House Bill No.",
            "Senate Bill No.",
            "a bill for an act",
            "Section not found",
            "Page not found",
            "Verify you are human",
            "CAPTCHA",
            "Access denied",
            "Cloudflare",
            "Enable Javascript",
            "Loading...",
        ):
            with self.subTest(bad=bad):
                self.assertFalse(validate_snapshot_text(200, bad + TX_TEXT, TX)[0])
        self.assertFalse(validate_snapshot_text(404, TX_TEXT, TX)[0])
        s = self.fetcher.fetch("GA", "https://advance.lexis.com/document")
        self.assertEqual(s["fetch_barrier"], "lexis-captcha")
        self.http.assert_not_called()
        self.browser.assert_not_called()

    def test_encoding_timeout_domains(self):
        """spec: Official-text snapshot capture and usability gate #1"""
        self.assertEqual(len(load_routes()), 50)
        self.assertTrue(is_official_url("WA", "https://sub.app.leg.wa.gov/test"))
        for host in [
            "law.justia.com",
            "findlaw.com",
            "law.cornell.edu",
            "wikipedia.org",
            "app.leg.wa.gov.example.com",
        ]:
            self.assertFalse(is_official_url("WA", "https://" + host))
        url = "https://www.akleg.gov/example"
        text = ("Section 1. " + "A person’s communication. " * 8).strip()
        self.http.return_value = response(url, 200, text.encode("cp1252"), "text/html")
        self.assertEqual(self.fetcher.fetch("AK", url)["cleaned_text"], text)
        self.http.side_effect = httpx.ConnectError("TLS chain failed")
        self.browser.return_value = TX, 200, "title", TX_TEXT
        self.assertTrue(self.fetcher.fetch("TX", TX)["usability_ok"])

    def test_rejects_unofficial_browser_destination(self):
        """spec: Official-text snapshot capture and usability gate #1"""
        self.http.return_value = response(TX, 403, "", "text/html")
        self.browser.return_value = (
            "https://law.justia.com/example",
            200,
            "Publisher",
            TX_TEXT,
        )
        with self.assertRaisesRegex(ValueError, "Unofficial capture"):
            self.fetcher.fetch("TX", TX)
        self.assertFalse(
            any(
                json.loads(p.read_text())["usability_ok"]
                for p in self.root.rglob("*.json")
            )
        )

    def test_never_browser_challenge(self):
        """spec: Official-text snapshot capture and usability gate #3"""
        for text in ["Verify you are human", "Cloudflare", "PawFirstDocAccess CAPTCHA"]:
            self.http.return_value = response(TX, 403, text, "text/html")
            self.assertFalse(self.fetcher.fetch("TX", TX)["usability_ok"])
        self.browser.assert_not_called()

    def test_host_delay(self):
        """spec: Hard caps and single-state execution #2"""
        with (
            patch("statute_ops.snapshot.time.monotonic", return_value=100),
            patch("statute_ops.snapshot.time.sleep") as sleep,
        ):
            self.fetcher._pace(TX)
            self.fetcher._pace(NY)
            sleep.assert_not_called()
            self.fetcher._pace(TX)
            sleep.assert_called_once_with(0.5)

    def test_next_shell_with_citation(self):
        """spec: Official-text snapshot capture and usability gate #1"""
        url = "https://alison.legislature.state.al.us/code-of-alabama?section=13A-11-31"
        shell = (
            "<title>Code of Alabama</title> Section 13A-11-31 "
            + "Search statutes menu navigation " * 8
        )
        self.http.return_value = response(url, 200, shell, "text/html")
        rendered = (
            "Code of Alabama Section 13A-11-31. "
            + "A person commits the offense of eavesdropping. " * 4
        )
        self.browser.return_value = url, 200, "Code of Alabama", rendered
        result = self.fetcher.fetch("AL", url, ["13A-11-31"])
        self.assertEqual(result["cleaned_text"], rendered)
        self.assertTrue(result["usability_ok"])

    def test_browser_retry_budget(self):
        """spec: Official-text snapshot capture and usability gate #1"""
        from playwright.sync_api import Error

        self.http.return_value = response(TX, 403, "Forbidden", "text/html")
        self.browser.side_effect = Error("browser unavailable")
        result = self.fetcher.fetch("TX", TX)
        self.assertEqual(result["fetch_barrier"], "bot-block")
        self.assertEqual(self.browser.call_count, 2)

    def test_delayed_render_and_challenge(self):
        from unittest.mock import MagicMock

        from playwright.sync_api import Response

        for final in [TX_TEXT, "Verify you are human"]:
            with patch("statute_ops.snapshot.sync_playwright") as playwright:
                page = playwright.return_value.__enter__.return_value.chromium.launch.return_value.new_page.return_value
                page.url = TX
                page.goto.return_value = MagicMock(spec=Response, status=200)
                shell = (
                    "Section 16.02 " + "Home | Index | Title | Previous | Next | " * 8
                )
                page.evaluate.side_effect = [(shell, "")] * 4 + [(final, "")]
                result = SnapshotFetcher._browser(
                    self.fetcher, load_routes()["TX"], TX, ["16.02"]
                )
                self.assertEqual(result[3], final)
                self.assertEqual(page.wait_for_timeout.call_count, 4)

    def test_lexis_search_after_human_challenge(self):
        from playwright.sync_api import Error

        route = load_routes()["TN"]
        section = "39-13-601"
        statute = TX_TEXT.replace("16.02", section)
        with (
            patch("statute_ops.snapshot.sync_playwright") as playwright,
            patch("statute_ops.snapshot.select.select", return_value=([True], [], [])),
            patch("builtins.input", side_effect=["", ""]) as human,
        ):
            page = playwright.return_value.__enter__.return_value.chromium.launch.return_value.new_page.return_value
            page.url = route.entry_url
            page.goto.return_value.status = 200
            page.evaluate.side_effect = [
                Error(
                    "Execution context was destroyed, most likely because of a navigation"
                ),
                ("Search", ""),
                ("Verify you are human", ""),
                (statute, ""),
            ]
            result = SnapshotFetcher._browser(
                self.fetcher, route, page.url, ["Tenn. Code § " + section], human=True
            )
            page.wait_for_load_state.assert_called_once_with("domcontentloaded")
            locator = page.locator.return_value
            locator.first.fill.assert_called_once_with(section)
            locator.first.press.assert_called_once_with("Enter")
            pattern = locator.filter.call_args.kwargs["has_text"]
            self.assertRegex("Section " + section, pattern)
            self.assertNotRegex(section + "0", pattern)
            locator.filter.return_value.first.click.assert_called_once_with(
                timeout=10000
            )
            self.assertEqual(result[3], statute)
            self.assertEqual(human.call_count, 2)

    def test_lexis_challenge_remaining_after_confirmation(self):
        route = load_routes()["TN"]
        with (
            patch("statute_ops.snapshot.sync_playwright") as playwright,
            patch("statute_ops.snapshot.select.select", return_value=([True], [], [])),
            patch("builtins.input", return_value=""),
        ):
            launch = playwright.return_value.__enter__.return_value.chromium.launch
            page = launch.return_value.new_page.return_value
            page.url = route.entry_url
            page.goto.return_value.status = 200
            for text, barrier in [
                ("Verify you are human", "lexis-captcha"),
                ("Cloudflare access denied", "bot-block"),
            ]:
                page.evaluate.return_value = (text, "")
                result = SnapshotFetcher._browser(
                    self.fetcher, route, page.url, ["39-13-601"], human=True
                )
                self.assertEqual(result[-1], barrier)
                page.locator.assert_not_called()

    def test_visible_chrome_stops_on_challenge_without_input(self):
        self.fetcher.visible_browser = True
        with (
            patch("statute_ops.snapshot.sync_playwright") as playwright,
            patch("builtins.input") as human,
        ):
            launch = playwright.return_value.__enter__.return_value.chromium.launch
            page = launch.return_value.new_page.return_value
            page.url = TX
            page.goto.return_value.status = 200
            page.evaluate.return_value = ("Verify you are human", "")
            result = SnapshotFetcher._browser(
                self.fetcher, load_routes()["TX"], TX, ["16.02"]
            )
            self.assertEqual(result[-1], "lexis-captcha")
            self.assertFalse(launch.call_args.kwargs["headless"])
            page.wait_for_timeout.assert_not_called()
            human.assert_not_called()

    def test_lexis_human_still_rejects_challenge_and_wrong_section(self):
        url = "https://advance.lexis.com/document"
        for text in [
            "Verify you are human " + TX_TEXT,
            TX_TEXT.replace("16.02", "16.03"),
        ]:
            self.assertFalse(
                validate_snapshot_text(200, text, url, ["16.02"], human=True)[0]
            )

    def test_section_dash_normalization(self):
        for printed, expected in [("10–401", "10-401"), ("10-401", "10–401")]:
            body = f"§ {printed}. " + TX_TEXT
            self.assertTrue(validate_snapshot_text(200, body, TX, [expected])[0])
            self.assertFalse(validate_snapshot_text(200, body, TX, ["10-40"])[0])

    def test_nav_only_section(self):
        text = (
            "Section 16.02. Interception "
            + "Home | Index | Title | Previous | Next | " * 10
        )
        self.assertFalse(validate_snapshot_text(200, text, TX, ["16.02"])[0])

    def test_amendment_markup(self):
        for tag in ("del", "strike", "s", "ins"):
            html = f"<body>{TX_TEXT} may <{tag}>not</{tag}> intercept</body>"
            self.http.return_value = response(TX, 200, html, "text/html")
            result = self.fetcher.fetch("TX", TX, ["16.02"])
            self.assertFalse(result["usability_ok"])
            self.assertEqual(result["usability_reason"], "non_codified_bill_markup")
        self.browser.assert_not_called()

    def test_block_headings_and_window_metadata(self):
        url = load_routes()["CO"].entry_url
        tokens = [f"18-9-{n}" for n in range(301, 306)]
        body = (
            "<p>"
            + ("preface " * 22000)
            + "</p>"
            + "".join(
                f"<p><strong>{token}</strong>. (1) A person shall retain this paragraph.</p>"
                for token in tokens
            )
        )
        body += "<p>" + ("tail " * 35000) + "See 18-9-301.</p>"
        self.http.return_value = response(url, 200, body, "text/html")
        snap = self.fetcher.fetch("CO", url, [*tokens, "18-9-399"])
        self.assertTrue(snap["windowed"])
        self.assertEqual(len(snap["cleaned_text"]), MAX_SECTION_TEXT_CHARS)
        self.assertEqual(snap["matched_tokens"], tokens)
        self.assertEqual(snap["missing_tokens"], ["18-9-399"])
        for token in tokens:
            self.assertIn("\n" + token + ". (1) A person", snap["cleaned_text"])
        saved = json.loads(next(self.root.rglob("*.json")).read_text())
        self.assertFalse(
            {"windowed", "matched_tokens", "missing_tokens"} & saved.keys()
        )

    def test_encoding_override_and_wrong_section_no_browser(self):
        url = load_routes()["AK"].entry_url
        text = "Section 1. “Private”—" + TX_TEXT.strip()
        self.http.return_value = response(
            url, 200, text.encode("cp1252"), "text/html; charset=ISO-8859-1"
        )
        snap = self.fetcher.fetch("AK", url, ["42.20.300"])
        self.assertEqual(snap["cleaned_text"], text)
        self.assertEqual(snap["usability_reason"], "missing expected section")
        self.browser.assert_not_called()

    def test_portal_metadata(self):
        from statute_ops.sources import is_gated_portal, is_lexis_gated

        routes = load_routes()
        self.assertIn("GraphQL", routes["AL"].instructions)
        self.assertEqual(routes["NM"].procedure_id, "new_mexico_qweri")
        for helper, states in [
            (is_lexis_gated, {"AR", "GA", "MS", "TN"}),
            (is_gated_portal, {"AR", "GA", "MS", "TN", "NM"}),
        ]:
            self.assertEqual(
                {s for s, r in routes.items() if helper(r, r.entry_url)}, states
            )
        self.assertTrue(is_gated_portal(routes["WA"], routes["NM"].entry_url))

    def test_capture_cleanup_before_validation(self):
        self.http.return_value = response(
            TX,
            200,
            "\ufeff" + TX_TEXT.replace("16.02", "16.\ufeff02"),
            "text/html; charset=utf-8",
        )
        self.assertEqual(
            self.fetcher.fetch("TX", TX, ["16.02"])["cleaned_text"], TX_TEXT.strip()
        )
        self.http.return_value = response(TX, 403, "", "text/html")
        self.browser.return_value = TX, 200, "title", "\ufeff" + TX_TEXT
        self.assertNotIn("\ufeff", self.fetcher.fetch("TX", TX)["cleaned_text"])

    def test_nxt_popup_boundaries(self):
        from statute_ops.snapshot import sanitize_text

        leak = '");\nwin.document.write(" "); win.document.write(document.getElementById(popup_id).innerHTML);'
        for tail in (
            "",
            "\n} function openObject(url) { var width = 1; } function openNamedPopup(a) { win.resizeTo(width,height) } // -->",
        ):
            self.assertEqual(
                sanitize_text("Definitions." + leak + tail + " (a) Wire means", "NJ"),
                "Definitions. (a) Wire means",
            )

    def test_popup_with_quoted_semicolon(self):
        from statute_ops.snapshot import sanitize_text

        text = 'Definitions. win.document.write("&nbsp;"); (a) Wire means'
        self.assertEqual(sanitize_text(text, "NJ"), "Definitions.  (a) Wire means")

    def test_annotation_boundaries(self):
        from statute_ops.snapshot import sanitize_text

        body = "Definitions and exceptions.\nSource: L. 97."
        for heading in ("18-9-304. Criminal penalty.", "PART 3", "ARTICLE 9"):
            text = (
                body + "\nANNOTATION\nPeople v. Morton, §\n18-10-101. More notes.\n" + heading + "\nCivil remedy."
            )
            self.assertEqual(
                sanitize_text(text, "CO"), body + "\n" + heading + "\nCivil remedy."
            )
        for heading in (
            "CASE ANNOTATIONS",
            "Attorney General’s Opinions:",
            "Law Review and Bar Journal References:",
        ):
            self.assertEqual(
                sanitize_text(body + "\n" + heading + "\nNotes", "KS"), body
            )

    def test_inline_colorado_annotations(self):
        from statute_ops.snapshot import sanitize_text

        body = "18-9-303. Wiretapping prohibited. Session Laws of Colorado 2006."
        for heading in ("18-9-304. Eavesdropping prohibited.", "PART 3", "ARTICLE 9",
                        "18-\n[…]\n9-110. Public buildings."):
            for sep in (" ", "\n"):
                text = (body + " ANNOTATION See § 18-8-211. More notes." + sep
                        + heading + " ANNOTATION Notes. 18-9-305. Exceptions.")
                self.assertEqual(sanitize_text(text, "CO"),
                                 body + sep + heading + " 18-9-305. Exceptions.")

    def test_kansas_annotation_citations_are_not_headings(self):
        from statute_ops.snapshot import sanitize_text

        for note in (
            "CASE ANNOTATIONS See K.S.A. 2023 Supp. 22-2513.",
            "Attorney General's Opinions: Attorney General Opinion No. 95-12.",
        ):
            with self.subTest(note=note):
                text = f"21-6101. Privacy. {note} More notes.\n22-2514. Interception."
                self.assertEqual(
                    sanitize_text(text, "KS"), "21-6101. Privacy.\n22-2514. Interception."
                )

    def test_kansas_annotations_resume_at_each_section(self):
        from statute_ops.snapshot import sanitize_text

        text = (
            "21-6101. Breach of privacy. CASE ANNOTATIONS See K.S.A. 22-2513. State v. X. "
            "22-2514. Authorized interception. Law Review and Bar Journal References: Notes.\n"
            "22-2517. Unlawful interception. Attorney General's Opinions: Notes. "
            "22-2518. Civil action. CASE ANNOTATIONS More notes."
        )
        self.assertEqual(
            sanitize_text(text, "KS"),
            "21-6101. Breach of privacy. 22-2514. Authorized interception.\n"
            "22-2517. Unlawful interception. 22-2518. Civil action.",
        )

    def test_registry_overrides_wrong_charset(self):
        url = load_routes()["AK"].entry_url
        text = "§ 1. “Private” includes a person’s call. " * 6
        self.http.return_value = response(
            url, 200, text.encode("windows-1252"), "text/html; charset=utf-8"
        )
        self.assertEqual(self.fetcher.fetch("AK", url)["cleaned_text"], text.strip())

    def test_nj_colon_section_marker_is_usable(self):
        text = (
            "2A:156A-3. Interception, disclosure, use of wire, electronic, oral communication; violation\n"
            "3. Except as otherwise specifically provided in this act, any person who purposely intercepts "
            "any wire, electronic or oral communication shall be guilty of a crime of the third degree."
        )
        ok, reason = validate_snapshot_text(
            200, text, "https://lis.njleg.state.nj.us/nxt/gateway.dll/statutes/1/112/2241", ["2A:156A-3"]
        )
        self.assertTrue(ok, reason)
