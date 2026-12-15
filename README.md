# monash-content-pipeline

[![CI](https://github.com/Waldo0926/monash-content-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/Waldo0926/monash-content-pipeline/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![PDF](https://img.shields.io/badge/PDF-Gotenberg_Chromium-0ea5e9)
![License](https://img.shields.io/badge/License-MIT-0ea5e9)

**English** · [简体中文](README.zh-CN.md)

Small Python scripts and a local CLI runner for diffing university page snapshots, drafting source-linked Chinese change briefs with a local LLM, rendering Markdown guides to HTML/PDF via Gotenberg, and generating 900x383 WeChat article covers with ComfyUI Flux and Pillow.

> **Sanitization notice:** Endpoints, sample snapshots, and deployment templates use placeholder domains (`example.edu`) and synthetic fixtures.

## What is implemented vs planned

This repository extracts the content helper scripts used around Monash student guides and WeChat articles.

Implemented today:

- **Snapshot diff (`pipeline/change_detector.py`)**: Prefers upstream original-language hashes or text (`source_hash` / `original_text`) when present, and falls back to whitespace-normalized SHA-256 over title and body so translation reruns and formatting churn do not trigger false diffs.
- **Local LLM change brief (`pipeline/summarize_local.py`)**: Calls an OpenAI-compatible local endpoint to draft up to 3 plain-text Chinese bullet points (`strip_markdown`, default `max_tokens=1200`, `[:2000]` excerpts) per modified page and guarantees the exact official URL appears in the output.
- **Q&A impact matcher (`pipeline/qa_proposals.py`)**: Matches changed official URLs against owner-curated SQLite Q&A rows (`source='owner'`) and builds `{qa_id, reason, answer, url}` JSON payloads for downstream review queues.
- **Handbook HTML/PDF builder (`pipeline/build_handbook_pdf.py`)**: Renders a directory of Markdown chapters into a standalone A4 HTML file with a cover and table of contents, and optionally posts it to Gotenberg (`deploy/docker-compose.yml`) to produce a PDF.
- **WeChat cover generator (`pipeline/generate_cover.py`)**: Requests a text-free background from local ComfyUI Flux (with `flock` locking and `POST /free` VRAM release in a `finally` block), then composites crisp Chinese/English text onto a 900x383 JPEG using Pillow.
- **End-to-end runner (`pipeline/run_pipeline.py`)**: Runs snapshot diff, offline or LLM review brief generation, and handbook HTML/PDF rendering in one command and writes `manifest.json` (and optionally queues pending Markdown updates via `--proposals-dir`).
- **Guarded proposal queue & snapshots (`pipeline/proposals.py`)**: Validates source URL grounding, blocks path traversal and duplicate normalized content or duplicate pending proposals, takes a pre-apply snapshot before writing approved `.md` files atomically, and supports `rollback` restoration.
- **Webhook review notifier (`pipeline/notify_webhook.py`)**: Formats pipeline manifests and review briefs for WeChat bridges or n8n, signs requests optionally with HMAC-SHA256 (`X-Pipeline-Signature`), supports `--dry-run`, and retries transient `429`/5xx/network errors with bounded backoff (also wired into `run_pipeline.py --webhook-url`).
- **Primary vs mirror consistency check (`pipeline/mirror_check.py`)**: Compares `schema_version` / `alembic_head`, per-table row counts within configured tolerances, and snapshot freshness/replication lag across HTTP endpoints, SQLite files, or JSON manifests, emitting JSON or Markdown reports and exiting non-zero on drift.

All items in [TODO.md](TODO.md) are now implemented.

## Quick start

```bash
# 1. Run unit tests
python3 -m unittest discover -s tests -v

# 2. Run the offline end-to-end example (diff + offline brief + handbook HTML)
python3 -m pipeline.run_pipeline \
  --prev examples/snapshot_prev.json \
  --curr examples/snapshot_curr.json \
  --articles-dir examples/articles \
  --out-dir ./out

# 3. Run individual steps directly
python3 pipeline/change_detector.py \
  --prev examples/snapshot_prev.json \
  --curr examples/snapshot_curr.json \
  --out ./out/diff.json

python3 pipeline/build_handbook_pdf.py \
  --input-dir examples/articles \
  --html-out ./out/handbook.html

# 4. Generate a 900x383 cover (requires local ComfyUI Flux and Pillow)
python3 pipeline/generate_cover.py \
  --title "Orientation Checklist" \
  --subtitle "Key dates and enrollment steps" \
  --badge "Campus Guide" \
  --out ./out/cover.jpg

# 5. Queue pending proposals from pipeline and inspect/approve/rollback
python3 -m pipeline.run_pipeline \
  --prev examples/snapshot_prev.json \
  --curr examples/snapshot_curr.json \
  --articles-dir examples/articles \
  --out-dir ./out \
  --proposals-dir ./state
python3 -m pipeline.proposals --state-dir ./state list --status pending
```

## Documentation

| Document | English | 中文 |
| --- | --- | --- |
| Overview | [README.md](README.md) | [README.zh-CN.md](README.zh-CN.md) |
| Scope | [docs/PROJECT_SCOPE.md](docs/PROJECT_SCOPE.md) | [docs/PROJECT_SCOPE.zh-CN.md](docs/PROJECT_SCOPE.zh-CN.md) |
| Architecture | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | [docs/ARCHITECTURE.zh-CN.md](docs/ARCHITECTURE.zh-CN.md) |
| Progress & TODO | [TODO.md](TODO.md) | [TODO.zh-CN.md](TODO.zh-CN.md) |
| Security Notes | [SECURITY.md](SECURITY.md) | N/A |

## License

MIT. See [LICENSE](LICENSE).
