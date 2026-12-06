#!/usr/bin/env python3
"""Run snapshot diff, review brief generation, and handbook HTML/PDF rendering in one command."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from pipeline.build_handbook_pdf import convert_via_gotenberg, render_handbook_html
from pipeline.change_detector import diff_snapshots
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
) -> dict[str, Any]:
    prev_pages = json.loads(prev_snapshot.read_text(encoding="utf-8"))
    curr_pages = json.loads(curr_snapshot.read_text(encoding="utf-8"))
    report = diff_snapshots(prev_pages, curr_pages)

    out_dir.mkdir(parents=True, exist_ok=True)
    diff_path = out_dir / "diff.json"
    diff_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    brief_path = out_dir / "review_brief.md"
    if llm_base_url:
        sections = ["# Page Change Review Brief\n"]
        for item in report.get("modified", []):
            brief = summarize_change(item, llm_base_url, llm_model)
            sections.append(f"## {item.get('title') or item['url']}\n\n{brief}\n")
        brief_path.write_text("\n".join(sections), encoding="utf-8")
        brief_mode = "llm"
    else:
        brief_path.write_text(build_offline_brief(report), encoding="utf-8")
        brief_mode = "offline"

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
    }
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
    )
    print(json.dumps(manifest["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
