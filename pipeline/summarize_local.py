#!/usr/bin/env python3
"""Generate source-linked Chinese review briefs from page diffs using a local OpenAI-compatible LLM."""
from __future__ import annotations

import argparse
import json
import re
import urllib.request
from pathlib import Path
from typing import Any


def strip_markdown(text: str) -> str:
    """Strip Markdown headings, bold/code markers, and bullet stars for plain-text chat delivery."""
    lines = []
    for raw_line in text.splitlines():
        line = re.sub(r"^\s*#{1,6}\s+", "", raw_line)
        line = re.sub(r"^\s*\*\s+", "· ", line)
        line = re.sub(r"\*\*([^*]+)\*\*", r"\1", line)
        line = re.sub(r"`([^`]+)`", r"\1", line)
        lines.append(line)
    return "\n".join(lines).strip()


def build_prompt(change: dict[str, Any]) -> str:
    return (
        "你是高校信息核对编辑。请根据下面页面变更前后文本，用简体中文纯文本（不使用Markdown符号）总结最多 3 条核心变化，\n"
        "严格遵守：\n"
        "1. 只总结文本中明确出现的变化，禁止补充原文没有的步骤或数字。\n"
        f"2. 结尾必须原样附上官方出处链接：{change['url']}\n\n"
        f"标题：{change.get('title', '')}\n"
        f"变更前：{change.get('prev_text', '')[:2000]}\n"
        f"变更后：{change.get('curr_text', '')[:2000]}\n"
    )


def validate_grounded_brief(text: str, source_url: str) -> bool:
    """Verify the generated review brief is non-empty and cites the exact official URL."""
    return bool(text and text.strip() and source_url in text)


def summarize_change(
    change: dict[str, Any],
    base_url: str,
    model: str,
    timeout: float = 60.0,
    max_tokens: int = 1200,
    plain_text: bool = True,
) -> str:
    payload = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": build_prompt(change)}],
            "temperature": 0.1,
            "max_tokens": max_tokens,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/chat/completions",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    content = data["choices"][0]["message"]["content"].strip()
    if plain_text:
        content = strip_markdown(content)
    if not validate_grounded_brief(content, change["url"]):
        content = f"{content}\n\n官方出处：{change['url']}"
    return content


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize detected page changes via local LLM.")
    parser.add_argument("--diff", required=True, type=Path)
    parser.add_argument("--base-url", default="http://127.0.0.1:11435/v1")
    parser.add_argument("--model", default="qwen3:14b")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    report = json.loads(args.diff.read_text(encoding="utf-8"))
    lines = ["# 官方页面变更审核摘要\n"]
    for item in report.get("modified", []):
        brief = summarize_change(item, args.base_url, args.model)
        lines.append(f"## {item.get('title') or item['url']}\n\n{brief}\n")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote review brief to {args.out}")


if __name__ == "__main__":
    main()
