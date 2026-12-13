# Architecture

## 1. Single Source of Truth Across Four Surfaces

1. **Canonical Primary Store** (Global VPS): Holds parsed handbook units, official guides, translations, and curated FAQs.
2. **Mainland Read-Only Mirror + WeChat Mini Program** (ICP-registered cloud host): Receives verified read-only snapshots from the primary store so Mini Program legal-domain and ICP requirements are met without duplicating authoring workflows.
3. **WeChat Q&A Bot**: Queries the primary API and local synced chunk index with verbatim quote verification.
4. **Local Compute Workstation** (This pipeline): Runs polite Playwright harvesting from residential/office IPs, detects diffs, generates Chinese review briefs via local GPU LLM, renders cover images via ComfyUI Flux + Pillow, and builds PDF handbooks via Gotenberg.

## 2. Noise-Resistant Change Detection

Raw HTML changes on almost every crawl due to CSRF tokens, asset digests, and timestamps. `pipeline/change_detector.py` normalizes whitespace and computes SHA-256 digests strictly over extracted main-body text and tracked metadata, reporting only `added`, `removed`, and `modified` pages.

## 3. Guarded Summarization, Cover Generation & PDF Compilation

- `pipeline/summarize_local.py`: `validate_grounded_brief` checks that the generated summary is non-empty and cites the exact canonical `url`. If the model output omits the link, `summarize_change` automatically appends `官方出处：<url>` before writing the review brief.
- `pipeline/generate_cover.py`: Generates a clean 900x383 WeChat article cover in two stages. First, it submits a text-free Flux.1-schnell workflow to local ComfyUI under a GPU file lock (`fcntl.flock` on Unix) and calls `POST /free` in a `finally` block to release VRAM immediately. Second, `composite_cover` center-crops the background, overlays a dark readability scrim, and draws the badge pill (sized dynamically via `draw.textbbox`), title, and subtitle with Pillow to avoid AI text hallucination.
- `pipeline/build_handbook_pdf.py`: Converts curated Markdown chapters into clean print-CSS HTML (`@page` headers/footers, page breaks) and posts the bundle to Gotenberg's `/forms/chromium/convert/html` endpoint when `--gotenberg-url` is provided.
- `pipeline/proposals.py`: Implements a guarded review queue (`ProposalStore`) so `run_pipeline(..., proposals_dir=...)` stages updates as `pending` JSON proposals without directly overwriting handbook Markdown sources. Applying a proposal verifies path containment (`safe_article_path`), source-URL grounding, and duplicate hashes, captures a full pre-apply snapshot of `articles_dir`, and writes atomically; `rollback_snapshot` restores prior Markdown files and removes files added afterwards.
