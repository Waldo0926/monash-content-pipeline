import importlib.util
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import generate_cover
from pipeline.build_handbook_pdf import convert_via_gotenberg, md_to_basic_html, render_handbook_html
from pipeline.change_detector import content_digest, diff_snapshots
from pipeline.generate_cover import DEFAULT_BADGE, build_flux_workflow, composite_cover
from pipeline.proposals import ProposalError, ProposalStore, safe_article_path
from pipeline.qa_proposals import build_qa_proposal_payload, find_matching_qa
from pipeline.run_pipeline import run_pipeline
from pipeline.summarize_local import build_prompt, strip_markdown, summarize_change, validate_grounded_brief

HAS_PILLOW = importlib.util.find_spec("PIL") is not None
ROOT = Path(__file__).resolve().parents[1]


class _FakeHttpResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, *_args) -> None:
        return None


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

    def test_change_detector_tracks_removed_pages_and_title_edits(self) -> None:
        prev = [
            {"url": "https://example.edu/keep", "title": "Old Title", "text": "Same body"},
            {"url": "https://example.edu/gone", "title": "Retired", "text": "Old page"},
        ]
        curr = [
            {"url": "https://example.edu/keep", "title": "New Title", "text": "Same body"},
        ]
        diff = diff_snapshots(prev, curr)
        self.assertEqual(diff["summary"], {"added": 0, "removed": 1, "modified": 1})
        self.assertEqual(diff["removed"][0]["url"], "https://example.edu/gone")
        self.assertNotEqual(content_digest(prev[0]), content_digest(curr[0]))

    def test_grounded_brief_requires_exact_url(self) -> None:
        self.assertTrue(validate_grounded_brief("学费上涨至 RM 50,880\nhttps://example.edu/a", "https://example.edu/a"))
        self.assertFalse(validate_grounded_brief("学费上涨至 RM 50,880", "https://example.edu/a"))

    def test_build_prompt_and_summarize_change_appends_missing_url(self) -> None:
        change = {
            "url": "https://example.edu/tuition",
            "title": "Tuition",
            "prev_text": "RM 48,000",
            "curr_text": "RM 50,880",
        }
        prompt = build_prompt(change)
        self.assertIn("https://example.edu/tuition", prompt)
        self.assertIn("RM 50,880", prompt)

        llm_reply = json.dumps(
            {"choices": [{"message": {"content": "1. 学费调整为 RM 50,880。"}}]}
        ).encode("utf-8")
        with mock.patch("urllib.request.urlopen", return_value=_FakeHttpResponse(llm_reply)):
            brief = summarize_change(change, "http://127.0.0.1:11435/v1", "qwen3:14b")

        self.assertIn("RM 50,880", brief)
        self.assertIn("https://example.edu/tuition", brief)

    def test_summarize_change_preserves_existing_source_url(self) -> None:
        change = {
            "url": "https://example.edu/dates",
            "title": "Dates",
            "prev_text": "31 March",
            "curr_text": "1 April",
        }
        llm_reply = json.dumps(
            {"choices": [{"message": {"content": "日期改为 1 April\n官方出处：https://example.edu/dates"}}]}
        ).encode("utf-8")
        with mock.patch("urllib.request.urlopen", return_value=_FakeHttpResponse(llm_reply)):
            brief = summarize_change(change, "http://127.0.0.1:11435/v1", "qwen3:14b")

        self.assertEqual(brief.count("https://example.edu/dates"), 1)

    def test_handbook_html_renderer_and_escaping(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "01_intro.md").write_text(
                "# Intro <script>\n\n- Check `WES` early.\n\nPlain <tag> paragraph.\n",
                encoding="utf-8",
            )
            doc = render_handbook_html(d, title="Test Handbook")
            self.assertIn("Test Handbook", doc)
            self.assertIn("<code>WES</code>", doc)
            self.assertIn("1. Intro &lt;script&gt;", doc)
            self.assertNotIn("<script>", doc)
            self.assertIn("&lt;tag&gt;", doc)

        self.assertEqual(md_to_basic_html("## Sub\n### Leaf\n- item"), "<h2>Sub</h2>\n<h3>Leaf</h3>\n<ul>\n<li>item</li>\n</ul>")

    def test_handbook_renderer_raises_on_empty_directory(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(FileNotFoundError):
                render_handbook_html(Path(td))

    def test_convert_via_gotenberg_posts_multipart_and_writes_pdf(self) -> None:
        captured = {}

        def fake_urlopen(req, timeout=120):
            captured["url"] = req.full_url
            captured["body"] = req.data
            return _FakeHttpResponse(b"%PDF-1.4 fake")

        with tempfile.TemporaryDirectory() as td:
            pdf_out = Path(td) / "out" / "handbook.pdf"
            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                convert_via_gotenberg("<html>hi</html>", "http://127.0.0.1:3000/", pdf_out)

            self.assertEqual(captured["url"], "http://127.0.0.1:3000/forms/chromium/convert/html")
            self.assertIn(b"<html>hi</html>", captured["body"])
            self.assertEqual(pdf_out.read_bytes(), b"%PDF-1.4 fake")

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

    def test_comfy_queue_and_free_vram(self) -> None:
        responses = [
            _FakeHttpResponse(json.dumps({"prompt_id": "job-1"}).encode("utf-8")),
            _FakeHttpResponse(
                json.dumps(
                    {
                        "job-1": {
                            "outputs": {
                                "7": {"images": [{"subfolder": "covers", "filename": "bg.png"}]}
                            }
                        }
                    }
                ).encode("utf-8")
            ),
        ]
        with (
            mock.patch.object(generate_cover, "COMFY_OUT", Path("/tmp/comfy-out")),
            mock.patch("urllib.request.urlopen", side_effect=responses),
        ):
            img_path = generate_cover._queue_and_wait({"1": {}}, "http://127.0.0.1:8188")
        self.assertEqual(img_path, Path("/tmp/comfy-out/covers/bg.png"))

        captured = {}

        def fake_free(req, timeout=10):
            captured["url"] = req.full_url
            captured["payload"] = json.loads(req.data.decode("utf-8"))
            return _FakeHttpResponse(b"{}")

        with mock.patch("urllib.request.urlopen", side_effect=fake_free):
            generate_cover._free_comfy_vram("http://127.0.0.1:8188/")
        self.assertEqual(captured["url"], "http://127.0.0.1:8188/free")
        self.assertEqual(captured["payload"], {"unload_models": True, "free_memory": True})

    def test_run_pipeline_end_to_end_on_examples(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "out"
            manifest = run_pipeline(
                prev_snapshot=ROOT / "examples" / "snapshot_prev.json",
                curr_snapshot=ROOT / "examples" / "snapshot_curr.json",
                articles_dir=ROOT / "examples" / "articles",
                out_dir=out_dir,
                title="Example Handbook",
            )
            self.assertEqual(manifest["summary"], {"added": 0, "removed": 0, "modified": 1})
            self.assertEqual(manifest["brief_mode"], "offline")
            self.assertTrue((out_dir / "diff.json").exists())
            self.assertTrue((out_dir / "review_brief.md").exists())
            self.assertTrue((out_dir / "handbook.html").exists())
            self.assertTrue((out_dir / "manifest.json").exists())

            brief_text = (out_dir / "review_brief.md").read_text(encoding="utf-8")
            self.assertIn("https://example.edu/tuition-fees", brief_text)
            html_text = (out_dir / "handbook.html").read_text(encoding="utf-8")
            self.assertIn("Example Handbook", html_text)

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

    def test_proposal_guards_apply_snapshot_and_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            articles = root / "articles"
            state = root / "state"
            articles.mkdir()
            (articles / "01_existing.md").write_text("# Fees\n\nOld text\nhttps://example.edu/fees\n", encoding="utf-8")

            store = ProposalStore(state)
            with self.assertRaises(ProposalError):
                safe_article_path(articles, "../escape.md")
            with self.assertRaises(ProposalError):
                store.create_proposal(articles, "updates/fees.md", "https://example.edu/fees", "# No URL", "Missing link")
            with self.assertRaises(ProposalError):
                store.create_proposal(
                    articles,
                    "01_existing.md",
                    "https://example.edu/fees",
                    "# Fees\n\nOld text\nhttps://example.edu/fees\n",
                    "No-op content",
                )

            prop = store.create_proposal(
                articles,
                "01_existing.md",
                "https://example.edu/fees",
                "# Fees\n\nUpdated text\n\nhttps://example.edu/fees\n",
                "Tuition changed",
            )
            with self.assertRaises(ProposalError):
                store.create_proposal(
                    articles,
                    "01_existing.md",
                    "https://example.edu/fees",
                    "# Fees\n\nUpdated text\n\nhttps://example.edu/fees\n",
                    "Duplicate pending",
                )

            added = store.create_proposal(
                articles,
                "updates/new_note.md",
                "https://example.edu/new",
                "# Note\n\nDetails\n\nhttps://example.edu/new\n",
                "New page",
            )

            approved1 = store.approve_proposal(prop["id"], articles)
            self.assertEqual(approved1["status"], "approved")
            self.assertIn("Updated text", (articles / "01_existing.md").read_text(encoding="utf-8"))

            store.approve_proposal(added["id"], articles)
            self.assertTrue((articles / "updates" / "new_note.md").exists())
            self.assertEqual(len(store.list_snapshots()), 2)

            rb = store.rollback_snapshot(approved1["snapshot_id"], articles)
            self.assertEqual(rb["restored"], 1)
            self.assertEqual(rb["removed"], 1)
            self.assertIn("Old text", (articles / "01_existing.md").read_text(encoding="utf-8"))
            self.assertFalse((articles / "updates" / "new_note.md").exists())

            prop3 = store.create_proposal(
                articles,
                "updates/rejected.md",
                "https://example.edu/r",
                "# R\n\nhttps://example.edu/r\n",
                "Check reject",
            )
            rejected = store.reject_proposal(prop3["id"], "Not needed")
            self.assertEqual(rejected["status"], "rejected")

    def test_run_pipeline_queues_pending_proposals_without_mutating_articles(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            articles = root / "articles"
            articles.mkdir()
            (articles / "01_welcome.md").write_text("# Welcome\n\nOriginal\n", encoding="utf-8")
            proposals = root / "state"
            out_dir = root / "out"

            manifest = run_pipeline(
                prev_snapshot=ROOT / "examples" / "snapshot_prev.json",
                curr_snapshot=ROOT / "examples" / "snapshot_curr.json",
                articles_dir=articles,
                out_dir=out_dir,
                proposals_dir=proposals,
            )
            self.assertEqual(len(manifest["proposals"]["created"]), 1)
            self.assertFalse((articles / "updates").exists())
            pending = ProposalStore(proposals).list_proposals(status="pending")
            self.assertEqual(len(pending), 1)
            self.assertEqual(pending[0]["source_url"], "https://example.edu/tuition-fees")

    def test_source_hash_and_original_text_prevent_translation_false_diffs(self) -> None:
        prev = [
            {
                "url": "https://example.edu/fees",
                "title": "Fees",
                "text": "学费 RM 1,000",
                "original_text": "Fee is RM 1,000",
            },
            {
                "url": "https://example.edu/visa",
                "title": "Visa",
                "text": "签证说明 v1",
                "source_hash": "hash-abc",
            },
        ]
        curr = [
            {
                "url": "https://example.edu/fees",
                "title": "Fees",
                "text": "学费估算 RM 1,000（译文润色）",
                "original_text": "Fee is   RM 1,000",
            },
            {
                "url": "https://example.edu/visa",
                "title": "Visa",
                "text": "签证说明 v2（译文重跑）",
                "source_hash": "hash-abc",
            },
        ]
        report = diff_snapshots(prev, curr)
        self.assertEqual(report["summary"], {"added": 0, "removed": 0, "modified": 0})
        self.assertEqual(content_digest({"title": "A", "text": "B"}), content_digest({"title": "A", "text": "B\n"}))

    def test_strip_markdown_and_qa_proposals_from_sqlite(self) -> None:
        cleaned = strip_markdown("### 标题\n* **关键点**：`code` 更新")
        self.assertEqual(cleaned, "标题\n· 关键点：code 更新")

        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "kb.sqlite"
            conn = sqlite3.connect(db_path)
            conn.execute("CREATE TABLE qa (id INTEGER PRIMARY KEY, answer TEXT, url TEXT, source TEXT)")
            conn.execute("CREATE TABLE qa_phrase (id INTEGER PRIMARY KEY, qa_id INTEGER, text TEXT)")
            conn.execute(
                "INSERT INTO qa VALUES (1, '旧答案：见 https://example.edu/fees', 'https://example.edu/fees', 'owner')"
            )
            conn.execute(
                "INSERT INTO qa VALUES (2, '自动答案', 'https://example.edu/fees', 'auto_ai')"
            )
            conn.execute("INSERT INTO qa_phrase VALUES (1, 1, '学费多少')")
            conn.commit()
            conn.close()

            matches = find_matching_qa(db_path, ["https://example.edu/fees#section"])
            self.assertEqual(len(matches), 1)
            self.assertEqual(matches[0]["qa_id"], 1)
            self.assertEqual(matches[0]["phrases"], ["学费多少"])

            payload = build_qa_proposal_payload(
                matches[0],
                {
                    "url": "https://example.edu/fees",
                    "title": "Fees",
                    "prev_text": "RM 1,000",
                    "curr_text": "RM 1,200",
                },
            )
            self.assertEqual(payload["qa_id"], 1)
            self.assertEqual(payload["url"], "https://example.edu/fees")
            self.assertIn("RM 1,200", payload["answer"])


if __name__ == "__main__":
    unittest.main()
