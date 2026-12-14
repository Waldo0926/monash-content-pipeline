#!/usr/bin/env python3
"""Noise-resistant normalized SHA-256 change detector for official-page snapshots."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any


def normalize_text(text: str) -> str:
    """Collapse whitespace noise so cosmetic formatting churn does not trigger false diffs."""
    return re.sub(r"\s+", " ", (text or "").strip())


def content_digest(page: dict[str, Any]) -> str:
    source_hash = (page.get("source_hash") or "").strip()
    if source_hash:
        return source_hash
    original_text = page.get("original_text")
    body = original_text if original_text is not None else page.get("text", "")
    canonical = json.dumps(
        {
            "title": normalize_text(page.get("title", "")),
            "text": normalize_text(body),
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def diff_snapshots(prev_pages: list[dict[str, Any]], curr_pages: list[dict[str, Any]]) -> dict[str, Any]:
    prev_map = {p["url"]: p for p in prev_pages}
    curr_map = {p["url"]: p for p in curr_pages}

    added = [curr_map[u] for u in sorted(curr_map.keys() - prev_map.keys())]
    removed = [prev_map[u] for u in sorted(prev_map.keys() - curr_map.keys())]
    modified: list[dict[str, Any]] = []

    for url in sorted(curr_map.keys() & prev_map.keys()):
        old_hash = content_digest(prev_map[url])
        new_hash = content_digest(curr_map[url])
        if old_hash != new_hash:
            modified.append(
                {
                    "url": url,
                    "title": curr_map[url].get("title", ""),
                    "prev_hash": old_hash,
                    "curr_hash": new_hash,
                    "prev_text": normalize_text(prev_map[url].get("text", "")),
                    "curr_text": normalize_text(curr_map[url].get("text", "")),
                }
            )

    return {
        "summary": {
            "added": len(added),
            "removed": len(removed),
            "modified": len(modified),
        },
        "added": added,
        "removed": removed,
        "modified": modified,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Diff two JSON snapshots of extracted official pages.")
    parser.add_argument("--prev", required=True, type=Path)
    parser.add_argument("--curr", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    prev_pages = json.loads(args.prev.read_text(encoding="utf-8"))
    curr_pages = json.loads(args.curr.read_text(encoding="utf-8"))
    report = diff_snapshots(prev_pages, curr_pages)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
