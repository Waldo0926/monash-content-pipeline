# TODO

## Completed
- [x] Define single-source-of-truth multi-channel architecture (Global Web, Mainland ICP Web + Mini Program, WeChat Bot, PDF Handbook)
- [x] Implement noise-resistant normalized SHA-256 change detector (`pipeline/change_detector.py`)
- [x] Implement source-linked local LLM change summarizer (`pipeline/summarize_local.py`)
- [x] Implement Markdown-to-HTML-to-PDF handbook generator for Gotenberg (`pipeline/build_handbook_pdf.py`)
- [x] Add automated unit tests and GitHub Actions CI

## Next
- [ ] Add ComfyUI Flux workflow template for consistent article cover generation (`pipeline/generate_cover.py`)
- [ ] Add webhook notifier to deliver change briefs to owner review queue (WeChat / n8n)
- [ ] Add schema-version consistency checker between primary store and mainland read-only mirror
