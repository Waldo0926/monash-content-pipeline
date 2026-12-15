"""Unit and fault-injection tests for webhook notifications, mirror consistency checks, LLM, and Gotenberg."""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import sqlite3
import tempfile
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from pipeline.build_handbook_pdf import convert_via_gotenberg
from pipeline.mirror_check import (
    MirrorCheckError,
    compare_store_manifests,
    format_markdown_report,
    load_store_manifest,
)
from pipeline.notify_webhook import WebhookDeliveryError, build_review_payload, post_webhook, sign_payload
from pipeline.run_pipeline import run_pipeline
from pipeline.summarize_local import summarize_change

ROOT = Path(__file__).resolve().parents[1]


class _FakeResponse:
    def __init__(self, body: bytes = b"{}", status: int = 200) -> None:
        self._body = body
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *_args) -> None:
        return None


def _http_error(code: int, msg: str = "error") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url="https://example.invalid/hook",
        code=code,
        msg=msg,
        hdrs=None,  # type: ignore[arg-type]
        fp=io.BytesIO(msg.encode("utf-8")),
    )


class TestWebhookNotifier(unittest.TestCase):
    def test_build_payload_and_hmac_signature_deterministic(self) -> None:
        manifest = {
            "summary": {"added": 1, "removed": 0, "modified": 2},
            "brief_mode": "llm",
            "proposals": {"created": ["prop-1"], "skipped": []},
        }
        payload = build_review_payload(manifest, brief_markdown="## Fees\nChanged to RM 50,880")
        self.assertTrue(payload["has_changes"])
        self.assertEqual(payload["proposals"]["created"], ["prop-1"])
        self.assertIn("added=1", payload["text"]["content"])

        body = b'{"hello":"world"}'
        sig = sign_payload(body, "secret-key")
        expected = "sha256=" + hmac.new(b"secret-key", body, hashlib.sha256).hexdigest()
        self.assertEqual(sig, expected)

    def test_post_webhook_dry_run_skips_network(self) -> None:
        called = False

        def fail_opener(*_args, **_kwargs):
            nonlocal called
            called = True
            raise AssertionError("network should not be called in dry_run")

        res = post_webhook(
            "https://example.invalid/webhook",
            {"event": "test"},
            secret="s3cr3t",
            dry_run=True,
            opener=fail_opener,
        )
        self.assertFalse(called)
        self.assertTrue(res["dry_run"])
        self.assertTrue(res["signed"])

    def test_post_webhook_retries_503_and_timeout_with_hmac(self) -> None:
        attempts = []
        sleeps = []

        def flaky_opener(req, timeout=10.0):
            attempts.append(
                {
                    "sig": req.get_header("X-pipeline-signature"),
                    "ct": req.get_header("Content-type"),
                    "timeout": timeout,
                }
            )
            if len(attempts) == 1:
                raise _http_error(503, "Service Unavailable")
            if len(attempts) == 2:
                raise TimeoutError("timed out")
            return _FakeResponse(b'{"ok":true}', status=200)

        res = post_webhook(
            "https://example.invalid/n8n/review",
            {"event": "review", "count": 1},
            secret="my-secret",
            max_attempts=3,
            backoff_base=0.25,
            sleep_fn=sleeps.append,
            opener=flaky_opener,
        )
        self.assertTrue(res["delivered"])
        self.assertEqual(res["attempts"], 3)
        self.assertEqual(res["status"], 200)
        self.assertEqual(sleeps, [0.25, 0.5])
        self.assertTrue(all(a["sig"] and a["sig"].startswith("sha256=") for a in attempts))

    def test_post_webhook_fails_fast_on_400_and_rejects_bad_scheme(self) -> None:
        calls = 0

        def bad_request(*_args, **_kwargs):
            nonlocal calls
            calls += 1
            raise _http_error(400, "Bad Request")

        with self.assertRaises(WebhookDeliveryError):
            post_webhook("https://example.invalid/hook", {"x": 1}, opener=bad_request, max_attempts=3)
        self.assertEqual(calls, 1)

        with self.assertRaises(WebhookDeliveryError):
            post_webhook("ftp://example.invalid/hook", {"x": 1})

    def test_run_pipeline_delivers_signed_webhook_when_configured(self) -> None:
        captured = {}

        def fake_urlopen(req, timeout=10.0):
            captured["url"] = req.full_url
            captured["sig"] = req.get_header("X-pipeline-signature")
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return _FakeResponse(b'{"ok":true}', status=202)

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "out"
            with mock.patch.dict("os.environ", {"TEST_HOOK_SECRET": "pipe-secret"}):
                with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                    manifest = run_pipeline(
                        prev_snapshot=ROOT / "examples" / "snapshot_prev.json",
                        curr_snapshot=ROOT / "examples" / "snapshot_curr.json",
                        articles_dir=ROOT / "examples" / "articles",
                        out_dir=out_dir,
                        webhook_url="https://example.invalid/hook",
                        webhook_secret_env="TEST_HOOK_SECRET",
                    )

        self.assertTrue(manifest["webhook"]["delivered"])
        self.assertEqual(manifest["webhook"]["status"], 202)
        self.assertEqual(captured["url"], "https://example.invalid/hook")
        self.assertTrue(captured["sig"].startswith("sha256="))
        self.assertTrue(captured["body"]["has_changes"])


class TestMirrorCheck(unittest.TestCase):
    def test_healthy_manifests_and_markdown_report(self) -> None:
        primary = {
            "alembic_head": "20261215_01",
            "exported_at": "2026-12-15T10:00:00Z",
            "tables": {"units": 1200, "guides": 48, "qa_entries": 320},
        }
        mirror = {
            "alembic_head": "20261215_01",
            "exported_at": "2026-12-15T09:50:00Z",
            "tables": {"units": 1200, "guides": 48, "qa_entries": 320},
        }
        report = compare_store_manifests(
            primary,
            mirror,
            max_lag_seconds=1800,
            max_age_seconds=1800,
            now=datetime(2026, 12, 15, 10, 5, 0, tzinfo=timezone.utc),
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["lag_seconds"], 600.0)
        md = format_markdown_report(report)
        self.assertIn("(PASS)", md)
        self.assertIn("| units | 1200 | 1200 | 0 | ok |", md)

    def test_detects_schema_drift_count_drift_and_staleness(self) -> None:
        primary = {
            "alembic_head": "rev_002",
            "exported_at": "2026-12-15T12:00:00Z",
            "tables": {"units": 1000, "guides": 50},
        }
        mirror = {
            "alembic_head": "rev_001",
            "exported_at": "2026-12-15T09:00:00Z",
            "tables": {"units": 950},
        }
        report = compare_store_manifests(primary, mirror, max_lag_seconds=3600, max_count_drift=5)
        self.assertFalse(report["ok"])
        self.assertFalse(report["schema_ok"])
        self.assertFalse(report["counts_ok"])
        self.assertFalse(report["freshness_ok"])
        self.assertEqual(report["table_diffs"]["guides"]["status"], "missing_on_mirror")

    def test_inspects_real_sqlite_databases_and_http_faults(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p_db = Path(td) / "primary.db"
            m_db = Path(td) / "mirror.db"
            for db_path, rev, count in [(p_db, "abc123", 2), (m_db, "abc123", 2)]:
                con = sqlite3.connect(db_path)
                con.execute("CREATE TABLE alembic_version (version_num TEXT NOT NULL)")
                con.execute("INSERT INTO alembic_version VALUES (?)", (rev,))
                con.execute("CREATE TABLE guides (id INTEGER PRIMARY KEY, slug TEXT)")
                for idx in range(count):
                    con.execute("INSERT INTO guides (slug) VALUES (?)", (f"guide-{idx}",))
                con.commit()
                con.close()

            p_doc = load_store_manifest(str(p_db))
            m_doc = load_store_manifest(str(m_db))
            report = compare_store_manifests(p_doc, m_doc, max_lag_seconds=60)
            self.assertTrue(report["ok"])
            self.assertEqual(report["table_diffs"]["guides"]["primary"], 2)

        with self.assertRaises(MirrorCheckError):
            load_store_manifest(
                "https://mirror.example.invalid/meta.json",
                opener=mock.Mock(side_effect=urllib.error.URLError("connection refused")),
            )


class TestUpstreamServiceFaultInjection(unittest.TestCase):
    def test_summarize_change_faults_and_empty_content(self) -> None:
        change = {
            "url": "https://example.edu/enrol",
            "title": "Enrol",
            "prev_text": "Old step",
            "curr_text": "New step",
        }
        with mock.patch("urllib.request.urlopen", side_effect=_http_error(500, "LLM down")):
            with self.assertRaises(urllib.error.HTTPError):
                summarize_change(change, "http://127.0.0.1:11435/v1", "qwen3:14b")

        with mock.patch("urllib.request.urlopen", return_value=_FakeResponse(b"not-json")):
            with self.assertRaises(json.JSONDecodeError):
                summarize_change(change, "http://127.0.0.1:11435/v1", "qwen3:14b")

        empty_choice = json.dumps({"choices": [{"message": {"content": "   "}}]}).encode("utf-8")
        with mock.patch("urllib.request.urlopen", return_value=_FakeResponse(empty_choice)):
            out = summarize_change(change, "http://127.0.0.1:11435/v1", "qwen3:14b")
        self.assertIn("https://example.edu/enrol", out)

    def test_gotenberg_fault_leaves_no_partial_pdf_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pdf_path = Path(td) / "handbook.pdf"
            with mock.patch("urllib.request.urlopen", side_effect=TimeoutError("gotenberg hung")):
                with self.assertRaises(TimeoutError):
                    convert_via_gotenberg("<html></html>", "http://127.0.0.1:3000", pdf_path)
            self.assertFalse(pdf_path.exists())
