# Architecture

## 1. Single Source of Truth Across Four Surfaces

1. **Canonical Primary Store** (Global VPS): Holds parsed handbook units, official guides, translations, and curated FAQs.
2. **Mainland Read-Only Mirror + WeChat Mini Program** (ICP-registered cloud host): Receives verified read-only snapshots from the primary store so Mini Program legal-domain and ICP requirements are met without duplicating authoring workflows.
3. **WeChat Q&A Bot**: Queries the primary API and local synced chunk index with verbatim quote verification.
4. **Local Compute Workstation** (This pipeline): Runs polite Playwright harvesting from residential/office IPs, detects diffs, generates Chinese review briefs via local GPU LLM, and builds PDF handbooks via Gotenberg.

## 2. Noise-Resistant Change Detection

Raw HTML changes on almost every crawl due to CSRF tokens, asset digests, and timestamps. `pipeline/change_detector.py` normalizes whitespace and computes SHA-256 digests strictly over extracted main-body text and tracked metadata, reporting only `added`, `removed`, and `modified` pages.

## 3. Guarded Summarization & PDF Generation

- `pipeline/summarize_local.py` requires every bullet point in a generated summary to cite the exact canonical `url` of the changed document; outputs missing the source link are rejected.
- `pipeline/build_handbook_pdf.py` converts curated Markdown chapters into clean print-CSS HTML (`@page` headers/footers, page breaks) and posts the bundle to Gotenberg's `/forms/chromium/convert/html` endpoint when `--gotenberg-url` is provided.
