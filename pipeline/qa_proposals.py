#!/usr/bin/env python3
"""Match changed official-page URLs against curated Q&A rows in SQLite and stage update payloads."""
from __future__ import annotations

import json
import sqlite3
import urllib.request
from pathlib import Path
from typing import Any

from pipeline.summarize_local import strip_markdown


def normalize_url(url: str | None) -> str:
    return (url or "").strip().split("#", 1)[0].rstrip("/").lower()


def find_matching_qa(db_path: Path, urls: list[str]) -> list[dict[str, Any]]:
    """Return owner-curated Q&A rows whose URL or answer cites any changed official URL."""
    targets = {normalize_url(u) for u in urls if normalize_url(u)}
    if not targets or not db_path.is_file():
        return []
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute("SELECT id, answer, url, source FROM qa ORDER BY id").fetchall()
        phrases_by_id: dict[int, list[str]] = {}
        for pr in conn.execute("SELECT qa_id, text FROM qa_phrase ORDER BY id").fetchall():
            phrases_by_id.setdefault(int(pr["qa_id"]), []).append(pr["text"])
    finally:
        conn.close()

    hits: list[dict[str, Any]] = []
    for row in rows:
        if row["source"] != "owner":
            continue
        row_url = normalize_url(row["url"])
        answer = row["answer"] or ""
        matched = next(
            (t for t in sorted(targets) if row_url == t or t in answer.lower()),
            None,
        )
        if matched:
            hits.append(
                {
                    "qa_id": int(row["id"]),
                    "phrases": phrases_by_id.get(int(row["id"]), []),
                    "answer": answer,
                    "url": row["url"],
                    "matched_url": matched,
                }
            )
    return hits


def build_qa_proposal_payload(
    qa_row: dict[str, Any],
    change: dict[str, Any],
    base_url: str = "",
    model: str = "qwen3:14b",
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Build a JSON payload compatible with downstream `propose-update --json-stdin --mark-shown`."""
    page_url = change.get("url") or qa_row.get("url") or ""
    title = change.get("title") or page_url
    reason = f"上游官方页面更新：{title}"
    old_answer = (qa_row.get("answer") or "").strip()

    if base_url:
        prompt = (
            "你正在协助维护高校学生问答库。官网页面刚发生了更新，请只修改原答案中与本次变更冲突的具体数字或要求，"
            "完整保留原有的结构、语气、注意事项和参考链接，输出纯文本新答案（不要解释、不要Markdown）。\n\n"
            f"官方页面：{title} ({page_url})\n"
            f"变更前摘要：{change.get('prev_text', '')[:1200]}\n"
            f"变更后摘要：{change.get('curr_text', '')[:1200]}\n\n"
            f"原问答答案：\n{old_answer}"
        )
        payload = json.dumps(
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.1,
                "max_tokens": 900,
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
        proposed = strip_markdown(data["choices"][0]["message"]["content"])
    else:
        curr_excerpt = change.get("curr_text", "")[:240].strip()
        proposed = f"{old_answer}\n\n[待人工核对官网更新：{curr_excerpt} {page_url}]".strip()

    return {
        "qa_id": int(qa_row["qa_id"]),
        "reason": reason,
        "answer": proposed,
        "url": qa_row.get("url") or page_url,
    }
