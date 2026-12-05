import tempfile
import unittest
from pathlib import Path

from pipeline.build_handbook_pdf import render_handbook_html
from pipeline.change_detector import diff_snapshots
from pipeline.summarize_local import validate_grounded_brief


class TestContentPipeline(unittest.TestCase):
    def test_change_detector_ignores_whitespace_churn(self) -> None:
        prev = [
            {"url": "https://example.edu/a", "title": "Fees", "text": "RM 48,000"},
            {"url": "https://example.edu/b", "title": "Dates", "text": "31 March"},
        ]
        curr = [
            {"url": "https://example.edu/a", "title": "Fees", "text": "RM 50,880"},
            {"url": "https://example.edu/b", "title": "Dates", "text": "31   March\n"},
            {"url": "https://example.edu/c", "title": "New", "text": "New page"},
        ]
        diff = diff_snapshots(prev, curr)
        self.assertEqual(diff["summary"], {"added": 1, "removed": 0, "modified": 1})
        self.assertEqual(diff["modified"][0]["url"], "https://example.edu/a")

    def test_grounded_brief_requires_exact_url(self) -> None:
        self.assertTrue(validate_grounded_brief("学费上涨至 RM 50,880\nhttps://example.edu/a", "https://example.edu/a"))
        self.assertFalse(validate_grounded_brief("学费上涨至 RM 50,880", "https://example.edu/a"))

    def test_handbook_html_renderer(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "01_intro.md").write_text("# Intro\n\n- Check `WES` early.\n", encoding="utf-8")
            doc = render_handbook_html(d, title="Test Handbook")
            self.assertIn("Test Handbook", doc)
            self.assertIn("<code>WES</code>", doc)
            self.assertIn("1. Intro", doc)


if __name__ == "__main__":
    unittest.main()
