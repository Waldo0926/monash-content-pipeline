# monash-content-pipeline

[![CI](https://github.com/Waldo0926/monash-content-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/Waldo0926/monash-content-pipeline/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![PDF](https://img.shields.io/badge/PDF-Gotenberg_Chromium-0ea5e9)
![Source](https://img.shields.io/badge/Model-Single_Source_of_Truth-16a34a)
![License](https://img.shields.io/badge/License-MIT-0ea5e9)

**English** · [简体中文](README.zh-CN.md)

An event-driven **single-source-of-truth content pipeline** for multi-channel student information platforms (global web app, mainland read-only web app, WeChat Mini Program, and WeChat Q&A bot): polite official-page change detection, source-grounded local LLM Chinese summarization, ComfyUI Flux + Pillow cover image generation, and automated HTML-to-PDF student handbook generation via Gotenberg.

> **Sanitization notice:** All endpoints, sample pages, and deployment templates use placeholder domains (`example.edu`) and synthetic fixtures. Official university pages remain the property of their respective institutions.

---

## Why this project exists

Maintaining four synchronized student-facing surfaces (a global site, an ICP-registered mainland read-only mirror, a WeChat Mini Program, and a WeChat Q&A bot) creates two operational risks:

1. **Silent policy drift**: Tuition fees, census dates, visa fees, and exchange availability change quietly across thousands of official pages.
2. **Multi-channel divergence**: Copy-pasting updates manually across web apps, official-account articles, and downloadable newcomer PDF handbooks causes stale advice.

`monash-content-pipeline` enforces a single-source workflow: detect normalized content-hash changes once → produce source-linked Chinese change briefs via a local OpenAI-compatible LLM → generate clean 900x383 article covers via ComfyUI Flux + Pillow (`pipeline/generate_cover.py`) and compile print-grade PDF handbooks automatically with Gotenberg (`pipeline/build_handbook_pdf.py`).

---

## Architecture Overview

```mermaid
flowchart LR
    SRC["Official Sources<br/>(Polite Harvest / Sitemap)"] --> DIFF["Change Detector<br/>(Normalized SHA-256 Diff)"]
    DIFF -->|"Changed Pages"| SUM["Local LLM Summarizer<br/>(OpenAI-Compatible Gateway<br/>+ Source Link Guard)"]
    DIFF -->|"Canonical KB"| DIST["Multi-Channel Distribution"]
    SUM -->|"Human Review Brief"| REVIEW["Editor / WeChat Review"]
    REVIEW --> COVER["Cover Generator<br/>(ComfyUI Flux + Pillow)"]
    DIST --> WEB_G["Global Web App"]
    DIST --> WEB_CN["Mainland Read-Only + Mini Program"]
    DIST --> BOT["WeChat Q&A Bot"]
    DIST --> PDF["Handbook PDF Builder<br/>(Gotenberg HTML -> PDF)"]
```

---

## Quick Start

```bash
# 1. Run unit tests (change detector, prompt guardrails, HTML handbook renderer, cover workflow)
python3 -m unittest discover -s tests -v

# 2. Detect normalized changes between two page snapshots
python3 pipeline/change_detector.py \
  --prev examples/snapshot_prev.json \
  --curr examples/snapshot_curr.json \
  --out ./out/diff.json

# 3. Render a print-ready HTML handbook (and optionally POST to Gotenberg for PDF)
python3 pipeline/build_handbook_pdf.py \
  --input-dir examples/articles \
  --html-out ./out/handbook.html

# 4. Generate a 900x383 WeChat article cover (requires local ComfyUI Flux + Pillow)
python3 pipeline/generate_cover.py \
  --title "Orientation Checklist" \
  --subtitle "Key dates and enrollment steps" \
  --badge "Campus Guide" \
  --out ./out/cover.jpg
```

---

## Documentation

| Document | English | 中文 |
|---|---|---|
| Overview | [README.md](README.md) | [README.zh-CN.md](README.zh-CN.md) |
| Project Scope | [docs/PROJECT_SCOPE.md](docs/PROJECT_SCOPE.md) | [docs/PROJECT_SCOPE.zh-CN.md](docs/PROJECT_SCOPE.zh-CN.md) |
| Architecture | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | [docs/ARCHITECTURE.zh-CN.md](docs/ARCHITECTURE.zh-CN.md) |
| Roadmap & Progress | [TODO.md](TODO.md) | [TODO.zh-CN.md](TODO.zh-CN.md) |
| Security Policy | [SECURITY.md](SECURITY.md) | N/A |
| AI Agent Rules | [AGENTS.md](AGENTS.md) | N/A |

## License

MIT. See [LICENSE](LICENSE).
