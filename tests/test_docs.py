import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PublicDocs(unittest.TestCase):
    def test_license_attribution(self):
        self.assertEqual(
            (ROOT / "LICENSE").read_text().splitlines()[2],
            "Copyright (c) 2026 Peter Scripps",
        )

    def test_intake_modes_and_official_portals(self):
        for name in ("SKILL.md", "README.md", "SPEC.md"):
            with self.subTest(name=name):
                doc = " ".join((ROOT / name).read_text().split())
                for phrase in (
                    "codified statutes from official state legislature sites only",
                    "no case-law checking",
                    "one bounded search call",
                    "split chapters",
                    "malformed discovery URLs",
                    "--skip-completeness",
                    "Lexis PAW",
                    "nmonesource.com",
                    "remain official sources",
                    "browser or Skydive",
                ):
                    self.assertIn(phrase, doc)
                self.assertNotRegex(
                    doc.lower(), "unchecked|unverified|open.question|settled_status"
                )
        skill_doc = (ROOT / "SKILL.md").read_text()
        for phrase in ("--capture-only", "CaptureBrief", "render_html"):
            self.assertIn(phrase, skill_doc)
