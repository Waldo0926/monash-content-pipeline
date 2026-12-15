#!/usr/bin/env python3
"""Deliver pipeline review briefs to an owner review webhook (WeChat bridge / n8n) with optional HMAC signing and bounded retries."""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


class WebhookDeliveryError(RuntimeError):
    """Raised when webhook configuration is invalid or retries are exhausted."""


def sign_payload(body: bytes, secret: str) -> str:
    """Compute hex-encoded HMAC-SHA256 signature header value for a JSON body."""
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def build_review_payload(
    manifest: dict[str, Any],
    brief_markdown: str = "",
    channel: str = "wechat-review",
    max_brief_chars: int = 3000,
) -> dict[str, Any]:
    """Build a compact JSON notification payload from pipeline manifest and Markdown brief."""
    summary = manifest.get("summary") or {}
    added = int(summary.get("added", 0))
    removed = int(summary.get("removed", 0))
    modified = int(summary.get("modified", 0))
    proposals = manifest.get("proposals") or {}
    created_ids = list(proposals.get("created") or [])
    skipped_reasons = list(proposals.get("skipped") or [])

    headline = (
        f"[monash-content-pipeline] added={added}, removed={removed}, "
        f"modified={modified}, queued={len(created_ids)}"
    )
    excerpt = brief_markdown.strip()
    if len(excerpt) > max_brief_chars:
        excerpt = excerpt[:max_brief_chars].rstrip() + "\n...(truncated)"

    message_text = f"{headline}\n\n{excerpt}".strip() if excerpt else headline
    return {
        "event": "content_pipeline_review",
        "channel": channel,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "brief_mode": manifest.get("brief_mode", "offline"),
        "summary": {
            "added": added,
            "removed": removed,
            "modified": modified,
        },
        "proposals": {
            "created": created_ids,
            "skipped_count": len(skipped_reasons),
        },
        "has_changes": bool(added or removed or modified or created_ids),
        "msgtype": "text",
        "text": {"content": message_text},
    }


def _should_retry_http(status_code: int) -> bool:
    return status_code == 429 or 500 <= status_code < 600


def post_webhook(
    url: str,
    payload: dict[str, Any],
    secret: str = "",
    timeout: float = 10.0,
    max_attempts: int = 3,
    backoff_base: float = 0.5,
    dry_run: bool = False,
    sleep_fn: Callable[[float], None] | None = None,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Post a JSON payload to a webhook endpoint with bounded exponential backoff."""
    open_fn = opener or urllib.request.urlopen
    do_sleep = sleep_fn or time.sleep
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise WebhookDeliveryError(f"Invalid webhook URL (must be http/https with host): {url!r}")
    if max_attempts < 1:
        raise WebhookDeliveryError(f"max_attempts must be >= 1, got {max_attempts}")

    if dry_run:
        return {
            "delivered": False,
            "dry_run": True,
            "attempts": 0,
            "status": None,
            "signed": bool(secret),
            "url": url,
            "payload": payload,
        }

    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": "monash-content-pipeline/1.0",
    }
    if secret:
        headers["X-Pipeline-Signature"] = sign_payload(body, secret)

    last_error = "unknown delivery error"
    for attempt in range(1, max_attempts + 1):
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with open_fn(req, timeout=timeout) as resp:
                status = int(getattr(resp, "status", 200) or 200)
                if hasattr(resp, "read"):
                    resp.read()
                if 200 <= status < 300:
                    return {
                        "delivered": True,
                        "dry_run": False,
                        "attempts": attempt,
                        "status": status,
                        "signed": bool(secret),
                        "url": url,
                    }
                last_error = f"HTTP {status}"
                if not _should_retry_http(status) or attempt >= max_attempts:
                    raise WebhookDeliveryError(f"Webhook returned {last_error} after {attempt} attempt(s)")
        except urllib.error.HTTPError as exc:
            last_error = f"HTTP {exc.code}"
            exc.close()
            if not _should_retry_http(exc.code) or attempt >= max_attempts:
                raise WebhookDeliveryError(f"Webhook failed with {last_error} after {attempt} attempt(s)") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt >= max_attempts:
                raise WebhookDeliveryError(f"Webhook failed after {attempt} attempt(s): {last_error}") from exc

        if backoff_base > 0:
            do_sleep(backoff_base * (2 ** (attempt - 1)))

    raise WebhookDeliveryError(f"Webhook delivery aborted: {last_error}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Send a pipeline review brief notification to a webhook (WeChat bridge / n8n)."
    )
    parser.add_argument("--manifest", required=True, type=Path, help="Path to manifest.json produced by run_pipeline")
    parser.add_argument("--brief", type=Path, default=None, help="Optional Markdown brief override path")
    parser.add_argument("--webhook-url", default="", help="Webhook URL (falls back to PIPELINE_WEBHOOK_URL)")
    parser.add_argument(
        "--webhook-secret-env",
        default="PIPELINE_WEBHOOK_SECRET",
        help="Environment variable name holding optional HMAC-SHA256 signing secret",
    )
    parser.add_argument("--channel", default="wechat-review", help="Target review channel label")
    parser.add_argument("--timeout", type=float, default=10.0, help="HTTP request timeout in seconds")
    parser.add_argument("--max-attempts", type=int, default=3, help="Maximum delivery attempts on transient errors")
    parser.add_argument("--skip-if-empty", action="store_true", help="Skip delivery when added/removed/modified are all 0")
    parser.add_argument("--dry-run", action="store_true", help="Print the built payload without making network calls")
    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    brief_path = args.brief
    if brief_path is None:
        raw_brief = (manifest.get("outputs") or {}).get("review_brief")
        if raw_brief:
            brief_path = Path(raw_brief)
    brief_text = brief_path.read_text(encoding="utf-8") if brief_path and brief_path.exists() else ""

    payload = build_review_payload(manifest, brief_markdown=brief_text, channel=args.channel)
    if args.skip_if_empty and not payload["has_changes"]:
        print(json.dumps({"delivered": False, "skipped": "no_changes"}, ensure_ascii=False))
        return

    webhook_url = args.webhook_url or os.environ.get("PIPELINE_WEBHOOK_URL", "")
    secret = os.environ.get(args.webhook_secret_env, "") if args.webhook_secret_env else ""
    if not webhook_url and not args.dry_run:
        raise SystemExit("Missing --webhook-url (or PIPELINE_WEBHOOK_URL env var)")

    target_url = webhook_url or "https://example.invalid/dry-run-webhook"
    result = post_webhook(
        url=target_url,
        payload=payload,
        secret=secret,
        timeout=args.timeout,
        max_attempts=args.max_attempts,
        dry_run=args.dry_run,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
