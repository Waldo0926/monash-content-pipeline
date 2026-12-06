# Project Scope & Requirements

## 1. Objectives
1. Detect genuine policy, fee, calendar, and exchange-program updates across official university pages without false positives from dynamic navigation/build hashes.
2. Generate concise, source-linked Chinese review briefs using a local OpenAI-compatible LLM (zero per-token API cost, human-in-the-loop before publishing).
3. Compile curated student guides into a versioned, print-ready PDF handbook via Gotenberg.
4. Keep global web, mainland ICP read-only web, WeChat Mini Program, and WeChat Q&A bot aligned to one canonical knowledge base.

## 2. In Scope
- Normalized content hashing and field-level diff engine (`pipeline/change_detector.py`).
- Source-grounded local LLM summarization CLI (`pipeline/summarize_local.py`) with strict URL provenance checks.
- Markdown-to-HTML-to-PDF handbook builder (`pipeline/build_handbook_pdf.py`).
- ComfyUI Flux + Pillow 900x383 article cover generator (`pipeline/generate_cover.py`).
- Gotenberg Docker Compose template (`deploy/docker-compose.yml`).
- Automated tests using synthetic fixtures (`tests/test_pipeline.py`).

## 3. Out of Scope
- Autonomous unreviewed publishing to public WeChat accounts.
- Mirroring copyrighted lecture slides or binary university attachments.
- Bypassing `robots.txt` or aggressive parallel scraping.
