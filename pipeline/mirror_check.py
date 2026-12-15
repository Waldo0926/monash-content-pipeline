#!/usr/bin/env python3
"""Check schema-version, row-count, and freshness consistency between canonical primary store and mainland read-only mirror."""
from __future__ import annotations

import argparse
import json
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


class MirrorCheckError(RuntimeError):
    """Raised when primary or mirror metadata cannot be loaded or parsed."""


def _parse_iso_timestamp(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _extract_schema_version(doc: dict[str, Any]) -> str:
    for key in ("schema_version", "alembic_head", "migration_version", "version"):
        val = doc.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return ""


def _extract_tables(doc: dict[str, Any]) -> dict[str, int]:
    raw = doc.get("tables")
    if raw is None:
        raw = doc.get("counts")
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise MirrorCheckError("Expected 'tables' or 'counts' to be a JSON object")
    out: dict[str, int] = {}
    for k, v in raw.items():
        if isinstance(v, bool) or not isinstance(v, int):
            raise MirrorCheckError(f"Table count for {k!r} must be an integer, got {v!r}")
        out[str(k)] = v
    return out


def _extract_timestamp(doc: dict[str, Any]) -> str:
    for key in ("exported_at", "synced_at", "updated_at", "generated_at", "timestamp"):
        val = doc.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _inspect_sqlite(db_path: Path) -> dict[str, Any]:
    if not db_path.exists():
        raise MirrorCheckError(f"SQLite file not found: {db_path}")
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        tables = [
            row[0]
            for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        schema_version = ""
        if "alembic_version" in tables:
            row = con.execute("SELECT version_num FROM alembic_version LIMIT 1").fetchone()
            if row and row[0]:
                schema_version = str(row[0])
        if not schema_version:
            user_ver = con.execute("PRAGMA user_version").fetchone()
            if user_ver is not None:
                schema_version = f"sqlite_user_version:{int(user_ver[0])}"

        counts: dict[str, int] = {}
        for tbl in tables:
            if tbl == "alembic_version":
                continue
            quoted = '"' + tbl.replace('"', '""') + '"'
            counts[tbl] = int(con.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0])

        mtime = datetime.fromtimestamp(db_path.stat().st_mtime, tz=timezone.utc).isoformat(timespec="seconds")
        return {
            "schema_version": schema_version,
            "tables": counts,
            "exported_at": mtime,
        }
    finally:
        con.close()


def load_store_manifest(
    target: str,
    timeout: float = 10.0,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Load store manifest from an http(s) endpoint, a local SQLite database, or a JSON file."""
    open_fn = opener or urllib.request.urlopen
    parsed = urllib.parse.urlsplit(target)
    if parsed.scheme in {"http", "https"}:
        req = urllib.request.Request(target, headers={"Accept": "application/json"}, method="GET")
        try:
            with open_fn(req, timeout=timeout) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise MirrorCheckError(f"Failed to load HTTP manifest from {target}: {exc}") from exc
        if not isinstance(raw, dict):
            raise MirrorCheckError(f"Manifest from {target} must be a JSON object")
        return raw

    path = Path(target)
    if path.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
        return _inspect_sqlite(path)

    if not path.exists():
        raise MirrorCheckError(f"Manifest file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise MirrorCheckError(f"Failed to parse JSON manifest {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise MirrorCheckError(f"Manifest file {path} must contain a JSON object")
    return raw


def compare_store_manifests(
    primary: dict[str, Any],
    mirror: dict[str, Any],
    max_lag_seconds: int = 3600,
    max_age_seconds: int | None = None,
    max_count_drift: int = 0,
    relative_drift_pct: float = 0.0,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Compare schema version, table counts, and replication freshness between primary and mirror."""
    issues: list[str] = []

    p_schema = _extract_schema_version(primary)
    m_schema = _extract_schema_version(mirror)
    if not p_schema or not m_schema:
        schema_ok = False
        issues.append(f"Missing schema_version/alembic_head (primary={p_schema!r}, mirror={m_schema!r})")
    elif p_schema != m_schema:
        schema_ok = False
        issues.append(f"Schema version mismatch: primary={p_schema!r}, mirror={m_schema!r}")
    else:
        schema_ok = True

    p_tables = _extract_tables(primary)
    m_tables = _extract_tables(mirror)
    all_tables = sorted(set(p_tables) | set(m_tables))
    table_diffs: dict[str, dict[str, Any]] = {}
    counts_ok = True

    for name in all_tables:
        in_p = name in p_tables
        in_m = name in m_tables
        p_cnt = p_tables.get(name)
        m_cnt = m_tables.get(name)
        if not in_p or not in_m:
            counts_ok = False
            status = "missing_on_mirror" if in_p else "extra_on_mirror"
            table_diffs[name] = {
                "primary": p_cnt,
                "mirror": m_cnt,
                "abs_diff": None,
                "allowed_drift": max_count_drift,
                "status": status,
            }
            issues.append(f"Table presence mismatch for {name!r}: {status}")
            continue

        assert p_cnt is not None and m_cnt is not None
        diff = abs(p_cnt - m_cnt)
        allowed = max(max_count_drift, int(p_cnt * (relative_drift_pct / 100.0)))
        ok_row = diff <= allowed
        if not ok_row:
            counts_ok = False
            issues.append(
                f"Row count drift on {name!r}: primary={p_cnt}, mirror={m_cnt}, diff={diff} > allowed={allowed}"
            )
        table_diffs[name] = {
            "primary": p_cnt,
            "mirror": m_cnt,
            "abs_diff": diff,
            "allowed_drift": allowed,
            "status": "ok" if ok_row else "drift",
        }

    p_ts_raw = _extract_timestamp(primary)
    m_ts_raw = _extract_timestamp(mirror)
    p_dt = _parse_iso_timestamp(p_ts_raw)
    m_dt = _parse_iso_timestamp(m_ts_raw)

    lag_seconds: float | None = None
    mirror_age_seconds: float | None = None
    freshness_ok = True

    if p_dt is not None and m_dt is not None:
        lag_seconds = round(max(0.0, (p_dt - m_dt).total_seconds()), 3)
        if lag_seconds > max_lag_seconds:
            freshness_ok = False
            issues.append(f"Mirror replication lag {lag_seconds}s exceeds max_lag_seconds={max_lag_seconds}s")
    elif max_age_seconds is None and (p_ts_raw or m_ts_raw):
        freshness_ok = False
        issues.append(f"Incomplete timestamps (primary={p_ts_raw!r}, mirror={m_ts_raw!r})")

    if max_age_seconds is not None:
        ref_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        if m_dt is None:
            freshness_ok = False
            issues.append("Mirror manifest has no timestamp for max_age_seconds SLA check")
        else:
            mirror_age_seconds = round(max(0.0, (ref_now - m_dt).total_seconds()), 3)
            if mirror_age_seconds > max_age_seconds:
                freshness_ok = False
                issues.append(
                    f"Mirror snapshot age {mirror_age_seconds}s exceeds max_age_seconds={max_age_seconds}s"
                )

    return {
        "ok": schema_ok and counts_ok and freshness_ok,
        "schema_ok": schema_ok,
        "counts_ok": counts_ok,
        "freshness_ok": freshness_ok,
        "primary_schema": p_schema,
        "mirror_schema": m_schema,
        "lag_seconds": lag_seconds,
        "mirror_age_seconds": mirror_age_seconds,
        "table_diffs": table_diffs,
        "issues": issues,
    }


def format_markdown_report(report: dict[str, Any]) -> str:
    """Format mirror consistency result as a readable Markdown report."""
    status = "PASS" if report["ok"] else "FAIL"
    lines = [
        f"# Primary vs Mainland Mirror Consistency ({status})",
        "",
        f"- Schema match: {'OK' if report['schema_ok'] else 'MISMATCH'} "
        f"(primary `{report['primary_schema'] or 'missing'}`, mirror `{report['mirror_schema'] or 'missing'}`)",
        f"- Table counts: {'OK' if report['counts_ok'] else 'DRIFT'}",
        f"- Freshness: {'OK' if report['freshness_ok'] else 'STALE'} "
        f"(lag_seconds={report['lag_seconds']})",
        "",
        "| Table | Primary | Mirror | Diff | Status |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for tbl, info in report.get("table_diffs", {}).items():
        p_val = "-" if info["primary"] is None else str(info["primary"])
        m_val = "-" if info["mirror"] is None else str(info["mirror"])
        d_val = "-" if info["abs_diff"] is None else str(info["abs_diff"])
        lines.append(f"| {tbl} | {p_val} | {m_val} | {d_val} | {info['status']} |")
    if report.get("issues"):
        lines.extend(["", "## Issues", ""])
        for item in report["issues"]:
            lines.append(f"- {item}")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verify schema version, row counts, and freshness between canonical primary and mainland mirror."
    )
    parser.add_argument("--primary", required=True, help="Primary manifest JSON path, SQLite DB, or http(s) URL")
    parser.add_argument("--mirror", required=True, help="Mirror manifest JSON path, SQLite DB, or http(s) URL")
    parser.add_argument("--max-lag-seconds", type=int, default=3600, help="Max allowed lag (primary_ts minus mirror_ts)")
    parser.add_argument("--max-age-seconds", type=int, default=None, help="Optional max mirror age vs UTC now")
    parser.add_argument("--max-count-drift", type=int, default=0, help="Absolute row count tolerance per table")
    parser.add_argument("--relative-drift-pct", type=float, default=0.0, help="Percentage row count tolerance per table")
    parser.add_argument("--timeout", type=float, default=10.0, help="HTTP timeout in seconds")
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    parser.add_argument("--out", type=Path, default=None, help="Optional output file path")
    args = parser.parse_args()

    try:
        primary_doc = load_store_manifest(args.primary, timeout=args.timeout)
        mirror_doc = load_store_manifest(args.mirror, timeout=args.timeout)
        report = compare_store_manifests(
            primary_doc,
            mirror_doc,
            max_lag_seconds=args.max_lag_seconds,
            max_age_seconds=args.max_age_seconds,
            max_count_drift=args.max_count_drift,
            relative_drift_pct=args.relative_drift_pct,
        )
    except MirrorCheckError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        raise SystemExit(2) from exc

    rendered = (
        format_markdown_report(report)
        if args.format == "markdown"
        else json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    )
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    if not report["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
