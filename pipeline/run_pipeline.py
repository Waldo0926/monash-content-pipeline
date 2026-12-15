#!/usr/bin/env python3
"""Run snapshot diff, review brief generation, and handbook HTML/PDF rendering in one command."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from pipeline.build_handbook_pdf import convert_via_gotenberg, render_handbook_html
from pipeline.change_detector import diff_snapshots
from pipeline.notify_webhook import build_review_payload, post_webhook
from pipeline.proposals import ProposalError, ProposalStore, slug_for_url
from pipeline.summarize_local import summarize_change


def build_offline_brief(report: dict[str, Any]) -> str:
    """Build a deterministic Markdown review brief when no local LLM endpoint is configured."""
    summary = report["summary"]
    lines = [
        "# Page Change Review Brief",
        "",
        f"- Added: {summary['added']}",
        f"- Removed: {summary['removed']}",
        f"- Modified: {summary['modified']}",
        "",
    ]
    for item in report.get("modified", []):
        title = item.get("title") or item["url"]
        lines.extend(
            [
                f"## {title}",
                "",
                f"- Source: {item['url']}",
                f"- Before: {item.get('prev_text', '')[:300]}",
                f"- After: {item.get('curr_text', '')[:300]}",
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def run_pipeline(
    prev_snapshot: Path,
    curr_snapshot: Path,
    articles_dir: Path,
    out_dir: Path,
    title: str = "Student Starter Handbook",
    llm_base_url: str = "",
    llm_model: str = "qwen3:14b",
    gotenberg_url: str = "",
    proposals_dir: Path | None = None,
    webhook_url: str = "",
    webhook_secret_env: str = "PIPELINE_WEBHOOK_SECRET",
) -> dict[str, Any]:
    prev_pages = json.loads(prev_snapshot.read_text(encoding="utf-8"))
    curr_pages = json.loads(curr_snapshot.read_text(encoding="utf-8"))
    report = diff_snapshots(prev_pages, curr_pages)

    out_dir.mkdir(parents=True, exist_ok=True)
    diff_path = out_dir / "diff.json"
    diff_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    brief_path = out_dir / "review_brief.md"
    briefs_by_url: dict[str, str] = {}
    if llm_base_url:
        sections = ["# Page Change Review Brief\n"]
        for item in report.get("modified", []):
            brief = summarize_change(item, llm_base_url, llm_model)
            briefs_by_url[item["url"]] = brief
            sections.append(f"## {item.get('title') or item['url']}\n\n{brief}\n")
        brief_path.write_text("\n".join(sections), encoding="utf-8")
        brief_mode = "llm"
    else:
        brief_path.write_text(build_offline_brief(report), encoding="utf-8")
        brief_mode = "offline"

    queued_summary: dict[str, list[str]] | None = None
    if proposals_dir is not None:
        store = ProposalStore(proposals_dir)
        created: list[str] = []
        skipped: list[str] = []
        for item in report.get("modified", []):
            url = item["url"]
            title_line = item.get("title") or url
            body = briefs_by_url.get(url) or (
                f"- Source: {url}\n- Before: {item.get('prev_text', '')[:300]}\n- After: {item.get('curr_text', '')[:300]}"
            )
            proposed_md = f"# {title_line}\n\n{body.strip()}\n\n官方出处：{url}\n"
            try:
                rec = store.create_proposal(
                    articles_dir=articles_dir,
                    target_file=slug_for_url(url),
                    source_url=url,
                    proposed_markdown=proposed_md,
                    reason=f"Modified upstream page: {title_line}",
                    prev_excerpt=item.get("prev_text", ""),
                    curr_excerpt=item.get("curr_text", ""),
                )
                created.append(rec["id"])
            except ProposalError as exc:
                skipped.append(str(exc))
        queued_summary = {"created": created, "skipped": skipped}

    html_doc = render_handbook_html(articles_dir, title=title)
    html_path = out_dir / "handbook.html"
    html_path.write_text(html_doc, encoding="utf-8")

    pdf_path: Path | None = None
    if gotenberg_url:
        pdf_path = out_dir / "handbook.pdf"
        convert_via_gotenberg(html_doc, gotenberg_url, pdf_path)

    manifest: dict[str, Any] = {
        "summary": report["summary"],
        "brief_mode": brief_mode,
        "outputs": {
            "diff": str(diff_path),
            "review_brief": str(brief_path),
            "handbook_html": str(html_path),
            "handbook_pdf": str(pdf_path) if pdf_path else None,
        },
        "proposals": queued_summary,
    }
    if webhook_url:
        payload = build_review_payload(manifest, brief_markdown=brief_path.read_text(encoding="utf-8"))
        secret = os.environ.get(webhook_secret_env, "") if webhook_secret_env else ""
        manifest["webhook"] = post_webhook(webhook_url, payload, secret=secret)

    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run snapshot diff, review brief generation, and handbook build end to end."
    )
    parser.add_argument("--prev", required=True, type=Path, help="Previous snapshot JSON")
    parser.add_argument("--curr", required=True, type=Path, help="Current snapshot JSON")
    parser.add_argument("--articles-dir", required=True, type=Path, help="Directory of Markdown articles")
    parser.add_argument("--out-dir", required=True, type=Path, help="Output directory for generated artifacts")
    parser.add_argument("--title", default="Student Starter Handbook")
    parser.add_argument("--llm-base-url", default="", help="Optional OpenAI-compatible base URL for LLM briefs")
    parser.add_argument("--llm-model", default="qwen3:14b")
    parser.add_argument("--gotenberg-url", default="", help="Optional Gotenberg URL to convert HTML to PDF")
    parser.add_argument("--proposals-dir", type=Path, help="Optional state directory to queue pending review proposals")
    parser.add_argument("--webhook-url", default="", help="Optional webhook URL to notify the review queue")
    parser.add_argument(
        "--webhook-secret-env",
        default="PIPELINE_WEBHOOK_SECRET",
        help="Env var holding optional HMAC-SHA256 webhook secret",
    )
    args = parser.parse_args()

    manifest = run_pipeline(
        prev_snapshot=args.prev,
        curr_snapshot=args.curr,
        articles_dir=args.articles_dir,
        out_dir=args.out_dir,
        title=args.title,
        llm_base_url=args.llm_base_url,
        llm_model=args.llm_model,
        gotenberg_url=args.gotenberg_url,
        proposals_dir=args.proposals_dir,
        webhook_url=args.webhook_url,
        webhook_secret_env=args.webhook_secret_env,
    )
    print(json.dumps(manifest["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
