import importlib.util
import tempfile
import unittest
from pathlib import Path

from pipeline.build_handbook_pdf import render_handbook_html
from pipeline.change_detector import diff_snapshots
from pipeline.generate_cover import DEFAULT_BADGE, build_flux_workflow, composite_cover
from pipeline.summarize_local import validate_grounded_brief

HAS_PILLOW = importlib.util.find_spec("PIL") is not None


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

    def test_build_flux_workflow_structure(self) -> None:
        wf = build_flux_workflow(
            prompt="sunlit campus courtyard",
            prefix="cover_test",
            width=1152,
            height=512,
            steps=4,
            seed=99,
        )
        self.assertEqual(wf["2"]["inputs"]["text"], "sunlit campus courtyard")
        self.assertEqual(wf["4"]["inputs"]["width"], 1152)
        self.assertEqual(wf["4"]["inputs"]["height"], 512)
        self.assertEqual(wf["5"]["inputs"]["seed"], 99)
        self.assertEqual(wf["5"]["inputs"]["steps"], 4)
        self.assertEqual(wf["7"]["inputs"]["filename_prefix"], "cover_test")
        self.assertEqual(DEFAULT_BADGE, "Campus Guide")

    @unittest.skipUnless(HAS_PILLOW, "Pillow is not installed")
    def test_composite_cover_outputs_900x383_rgb(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bg_path = root / "bg.png"
            out_path = root / "out" / "cover.jpg"
            Image.new("RGB", (1152, 512), color=(40, 80, 120)).save(bg_path)

            result = composite_cover(
                bg_path=bg_path,
                out_path=out_path,
                title="Orientation Guide",
                subtitle="Key dates and enrollment checklist",
                badge="Campus Guide",
            )
            self.assertEqual(result, out_path)
            self.assertTrue(out_path.exists())
            with Image.open(out_path) as rendered:
                self.assertEqual(rendered.size, (900, 383))
                self.assertEqual(rendered.mode, "RGB")


if __name__ == "__main__":
    unittest.main()
