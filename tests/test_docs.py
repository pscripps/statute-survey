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
        skill = " ".join((ROOT / "SKILL.md").read_text().split())
        default, _, fast = skill.partition("--fast-unchecked")
        for phrase in (
            "official codified statutes",
            "one bounded external search call",
            "split chapters",
            "preliminary case-law",
            "open questions",
            "flags separately",
        ):
            self.assertIn(phrase, default)
        self.assertIn("statutes only", fast)
        self.assertIn("every row `unchecked`", fast)
        for phrase in ("Lexis PAW", "nmonesource.com", "official sources", "Skydive"):
            self.assertIn(phrase, skill)
