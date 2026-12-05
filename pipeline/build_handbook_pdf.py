#!/usr/bin/env python3
"""Render curated Markdown chapters into print-ready HTML and optionally convert to PDF via Gotenberg."""
from __future__ import annotations

import argparse
import html
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


def md_to_basic_html(md_text: str) -> str:
    """Zero-dependency safe Markdown subset renderer (headings, lists, paragraphs)."""
    lines = md_text.splitlines()
    out: list[str] = []
    in_list = False
    for raw in lines:
        line = raw.strip()
        if not line:
            if in_list:
                out.append("</ul>")
                in_list = False
            continue
        if line.startswith("### "):
            if in_list:
                out.append("</ul>")
                in_list = False
            out.append(f"<h3>{html.escape(line[4:])}</h3>")
        elif line.startswith("## "):
            if in_list:
                out.append("</ul>")
                in_list = False
            out.append(f"<h2>{html.escape(line[3:])}</h2>")
        elif line.startswith("# "):
            if in_list:
                out.append("</ul>")
                in_list = False
            out.append(f"<h1>{html.escape(line[2:])}</h1>")
        elif line.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", html.escape(line[2:]))
            out.append(f"<li>{escaped}</li>")
        else:
            if in_list:
                out.append("</ul>")
                in_list = False
            escaped = html.escape(line)
            escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
            out.append(f"<p>{escaped}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


def render_handbook_html(input_dir: Path, title: str = "Student Starter Handbook") -> str:
    chapters = sorted(input_dir.glob("*.md"))
    if not chapters:
        raise FileNotFoundError(f"No .md files found in {input_dir}")

    toc_items: list[str] = []
    body_blocks: list[str] = []
    for idx, path in enumerate(chapters, start=1):
        text = path.read_text(encoding="utf-8")
        first_heading = next((ln[2:].strip() for ln in text.splitlines() if ln.startswith("# ")), path.stem)
        toc_items.append(f"<li>{idx}. {html.escape(first_heading)}</li>")
        body_blocks.append(f'<section class="chapter">{md_to_basic_html(text)}</section>')

    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <title>{html.escape(title)}</title>
  <style>
    @page {{ size: A4; margin: 20mm 18mm; }}
    body {{ font-family: "Noto Sans CJK SC", "PingFang SC", sans-serif; color: #1f2937; line-height: 1.65; }}
    .cover {{ page-break-after: always; padding-top: 50mm; text-align: center; }}
    .cover h1 {{ font-size: 28pt; margin-bottom: 12px; color: #0f172a; }}
    .cover p {{ color: #475569; }}
    .toc {{ page-break-after: always; }}
    .chapter {{ page-break-before: always; }}
    h1 {{ color: #1d4ed8; border-bottom: 2px solid #dbeafe; padding-bottom: 6px; }}
    code {{ background: #f1f5f9; padding: 2px 5px; border-radius: 4px; }}
  </style>
</head>
<body>
  <div class="cover">
    <h1>{html.escape(title)}</h1>
    <p>Generated from single-source knowledge base · {generated_at}</p>
  </div>
  <div class="toc">
    <h2>Contents / 目录</h2>
    <ol>{''.join(toc_items)}</ol>
  </div>
  {''.join(body_blocks)}
</body>
</html>
"""


def convert_via_gotenberg(html_content: str, gotenberg_url: str, pdf_out: Path) -> None:
    boundary = "----HandbookBoundary987654321"
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="files"; filename="index.html"\r\n'
        "Content-Type: text/html; charset=utf-8\r\n\r\n"
        f"{html_content}\r\n"
        f"--{boundary}--\r\n"
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{gotenberg_url.rstrip('/')}/forms/chromium/convert/html",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        pdf_out.parent.mkdir(parents=True, exist_ok=True)
        pdf_out.write_bytes(resp.read())


def main() -> None:
    parser = argparse.ArgumentParser(description="Render curated Markdown guides into print HTML/PDF.")
    parser.add_argument("--input-dir", required=True, type=Path)
    parser.add_argument("--title", default="Student Starter Handbook")
    parser.add_argument("--html-out", required=True, type=Path)
    parser.add_argument("--gotenberg-url", default="")
    parser.add_argument("--pdf-out", type=Path, default=None)
    args = parser.parse_args()

    html_doc = render_handbook_html(args.input_dir, title=args.title)
    args.html_out.parent.mkdir(parents=True, exist_ok=True)
    args.html_out.write_text(html_doc, encoding="utf-8")
    print(f"Rendered HTML handbook: {args.html_out}")

    if args.gotenberg_url and args.pdf_out:
        convert_via_gotenberg(html_doc, args.gotenberg_url, args.pdf_out)
        print(f"Generated PDF via Gotenberg: {args.pdf_out}")


if __name__ == "__main__":
    main()
