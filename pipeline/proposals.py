#!/usr/bin/env python3
"""Human-reviewed proposal queue and pre-apply snapshots for handbook Markdown updates."""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any

from pipeline.summarize_local import validate_grounded_brief


class ProposalError(ValueError):
    """Raised when a proposal violates deterministic guards or lifecycle rules."""


def normalize_markdown(text: str) -> str:
    """Normalize whitespace for duplicate-content detection."""
    return re.sub(r"\s+", " ", text).strip()


def markdown_hash(text: str) -> str:
    """Compute SHA-256 over whitespace-normalized Markdown content."""
    return hashlib.sha256(normalize_markdown(text).encode("utf-8")).hexdigest()


def safe_article_path(articles_dir: Path, target_file: str) -> Path:
    """Ensure target_file stays strictly inside articles_dir and targets a .md file."""
    if not target_file or target_file.startswith("/") or "\\" in target_file:
        raise ProposalError(f"Unsafe target path: {target_file!r}")
    base = articles_dir.resolve()
    candidate = (base / target_file).resolve()
    try:
        rel = candidate.relative_to(base)
    except ValueError as exc:
        raise ProposalError(f"Target escapes articles_dir: {target_file!r}") from exc
    if rel.suffix.lower() != ".md" or any(part.startswith("..") for part in rel.parts):
        raise ProposalError(f"Target must be a .md file inside articles_dir: {target_file!r}")
    return candidate


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slug_for_url(url: str) -> str:
    """Derive a deterministic, safe relative Markdown filename from a page URL."""
    cleaned = re.sub(r"^https?://", "", url).strip("/")
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", cleaned).strip("-") or "page"
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:8]
    return f"updates/{slug[:48]}-{digest}.md"


class ProposalStore:
    """File-backed queue of pending Markdown updates plus pre-apply snapshots."""

    def __init__(self, state_dir: Path) -> None:
        self.state_dir = state_dir.resolve()
        self.proposals_dir = self.state_dir / "proposals"
        self.snapshots_dir = self.state_dir / "snapshots"
        self.proposals_dir.mkdir(parents=True, exist_ok=True)
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)

    def _proposal_path(self, proposal_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", proposal_id):
            raise ProposalError(f"Invalid proposal id: {proposal_id!r}")
        return self.proposals_dir / f"{proposal_id}.json"

    def _snapshot_dir(self, snapshot_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", snapshot_id):
            raise ProposalError(f"Invalid snapshot id: {snapshot_id!r}")
        return self.snapshots_dir / snapshot_id

    def get_proposal(self, proposal_id: str) -> dict[str, Any]:
        path = self._proposal_path(proposal_id)
        if not path.is_file():
            raise ProposalError(f"Proposal not found: {proposal_id}")
        return json.loads(path.read_text(encoding="utf-8"))

    def list_proposals(self, status: str | None = None) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for path in sorted(self.proposals_dir.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            if status is None or data.get("status") == status:
                out.append(data)
        return out

    def create_proposal(
        self,
        articles_dir: Path,
        target_file: str,
        source_url: str,
        proposed_markdown: str,
        reason: str,
        *,
        prev_excerpt: str = "",
        curr_excerpt: str = "",
    ) -> dict[str, Any]:
        if not reason.strip():
            raise ProposalError("Proposal reason must be non-empty.")
        if not source_url.strip():
            raise ProposalError("Proposal source_url must be non-empty.")
        if not validate_grounded_brief(proposed_markdown, source_url):
            raise ProposalError("Proposed markdown must cite the exact canonical source_url.")

        target_path = safe_article_path(articles_dir, target_file)
        rel_target = target_path.relative_to(articles_dir.resolve()).as_posix()
        content_hash = markdown_hash(proposed_markdown)

        if target_path.is_file():
            existing_hash = markdown_hash(target_path.read_text(encoding="utf-8"))
            if existing_hash == content_hash:
                raise ProposalError(f"duplicate_content:{rel_target}")

        for existing in self.list_proposals(status="pending"):
            if existing.get("target_file") == rel_target and existing.get("content_hash") == content_hash:
                raise ProposalError(f"duplicate_pending:{existing['id']}")

        proposal_id = f"prop-{uuid.uuid4().hex[:12]}"
        record: dict[str, Any] = {
            "id": proposal_id,
            "status": "pending",
            "target_file": rel_target,
            "source_url": source_url,
            "reason": reason.strip(),
            "content_hash": content_hash,
            "prev_excerpt": prev_excerpt[:300],
            "curr_excerpt": curr_excerpt[:300],
            "proposed_markdown": proposed_markdown,
            "created_at": _utc_now(),
        }
        _atomic_write(
            self._proposal_path(proposal_id),
            json.dumps(record, ensure_ascii=False, indent=2) + "\n",
        )
        return record

    def create_snapshot(self, articles_dir: Path, message: str) -> dict[str, Any]:
        base = articles_dir.resolve()
        base.mkdir(parents=True, exist_ok=True)
        snap_id = f"snap-{uuid.uuid4().hex[:12]}"
        snap_dir = self._snapshot_dir(snap_id)
        files_dir = snap_dir / "files"
        files_dir.mkdir(parents=True, exist_ok=True)

        file_hashes: dict[str, str] = {}
        for md_file in sorted(base.rglob("*.md")):
            if not md_file.is_file():
                continue
            rel = md_file.relative_to(base)
            dest = files_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            text = md_file.read_text(encoding="utf-8")
            _atomic_write(dest, text)
            file_hashes[rel.as_posix()] = markdown_hash(text)

        meta: dict[str, Any] = {
            "id": snap_id,
            "message": message,
            "created_at": _utc_now(),
            "files": file_hashes,
        }
        _atomic_write(
            snap_dir / "metadata.json",
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        )
        return meta

    def list_snapshots(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for meta_path in sorted(self.snapshots_dir.glob("*/metadata.json")):
            out.append(json.loads(meta_path.read_text(encoding="utf-8")))
        return out

    def approve_proposal(self, proposal_id: str, articles_dir: Path) -> dict[str, Any]:
        record = self.get_proposal(proposal_id)
        if record.get("status") != "pending":
            raise ProposalError(f"Proposal {proposal_id} is {record.get('status')}, expected pending.")
        target_path = safe_article_path(articles_dir, record["target_file"])
        snap = self.create_snapshot(articles_dir, f"apply:{proposal_id}:{record['target_file']}")
        _atomic_write(target_path, record["proposed_markdown"])
        record["status"] = "approved"
        record["snapshot_id"] = snap["id"]
        record["applied_at"] = _utc_now()
        _atomic_write(
            self._proposal_path(proposal_id),
            json.dumps(record, ensure_ascii=False, indent=2) + "\n",
        )
        return record

    def reject_proposal(self, proposal_id: str, note: str = "") -> dict[str, Any]:
        record = self.get_proposal(proposal_id)
        if record.get("status") != "pending":
            raise ProposalError(f"Proposal {proposal_id} is {record.get('status')}, expected pending.")
        record["status"] = "rejected"
        record["rejected_note"] = note
        record["rejected_at"] = _utc_now()
        _atomic_write(
            self._proposal_path(proposal_id),
            json.dumps(record, ensure_ascii=False, indent=2) + "\n",
        )
        return record

    def rollback_snapshot(self, snapshot_id: str, articles_dir: Path) -> dict[str, Any]:
        snap_dir = self._snapshot_dir(snapshot_id)
        meta_path = snap_dir / "metadata.json"
        if not meta_path.is_file():
            raise ProposalError(f"Snapshot not found: {snapshot_id}")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        files_dir = snap_dir / "files"
        base = articles_dir.resolve()
        base.mkdir(parents=True, exist_ok=True)

        expected = set(meta.get("files", {}).keys())
        removed = 0
        for current_md in sorted(base.rglob("*.md")):
            if not current_md.is_file():
                continue
            rel = current_md.relative_to(base).as_posix()
            if rel not in expected:
                current_md.unlink()
                removed += 1

        restored = 0
        for rel in sorted(expected):
            src = files_dir / rel
            dest = safe_article_path(base, rel)
            if src.is_file():
                _atomic_write(dest, src.read_text(encoding="utf-8"))
                restored += 1

        return {"snapshot_id": snapshot_id, "restored": restored, "removed": removed}


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect, approve, reject, or roll back content proposals.")
    parser.add_argument("--state-dir", required=True, type=Path, help="Proposal & snapshot state directory")
    parser.add_argument("--articles-dir", type=Path, help="Articles directory for approve/rollback")
    sub = parser.add_subparsers(dest="action", required=True)

    ls = sub.add_parser("list", help="List proposals")
    ls.add_argument("--status", choices=["pending", "approved", "rejected"])

    app = sub.add_parser("approve", help="Create snapshot and apply a pending proposal")
    app.add_argument("proposal_id")

    rej = sub.add_parser("reject", help="Reject a pending proposal")
    rej.add_argument("proposal_id")
    rej.add_argument("--note", default="")

    sub.add_parser("snapshots", help="List snapshots")

    rb = sub.add_parser("rollback", help="Restore articles_dir from a snapshot")
    rb.add_argument("snapshot_id")

    args = parser.parse_args()
    store = ProposalStore(args.state_dir)
    if args.action == "list":
        print(json.dumps(store.list_proposals(status=args.status), ensure_ascii=False, indent=2))
    elif args.action == "approve":
        if not args.articles_dir:
            raise SystemExit("--articles-dir is required for approve")
        print(json.dumps(store.approve_proposal(args.proposal_id, args.articles_dir), ensure_ascii=False, indent=2))
    elif args.action == "reject":
        print(json.dumps(store.reject_proposal(args.proposal_id, args.note), ensure_ascii=False, indent=2))
    elif args.action == "snapshots":
        print(json.dumps(store.list_snapshots(), ensure_ascii=False, indent=2))
    elif args.action == "rollback":
        if not args.articles_dir:
            raise SystemExit("--articles-dir is required for rollback")
        print(json.dumps(store.rollback_snapshot(args.snapshot_id, args.articles_dir), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
