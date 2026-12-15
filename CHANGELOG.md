# Changelog

## 2026-12-16

- Added `pipeline/notify_webhook.py` (`build_review_payload`, `post_webhook`, `sign_payload`) with optional `X-Pipeline-Signature` HMAC-SHA256 signing, `--dry-run`, bounded retry backoff, and `--webhook-url` integration in `pipeline/run_pipeline.py`.
- Added `pipeline/mirror_check.py` (`load_store_manifest`, `compare_store_manifests`, `format_markdown_report`) to verify schema version equality, table row-count tolerances, and replication lag/age SLAs across JSON manifests, SQLite databases, and HTTP endpoints.
- Added `tests/test_fault_and_ops.py` covering webhook retries/signatures, mirror drift detection, and LLM/Gotenberg fault injection, and updated `TODO.md`, `TODO.zh-CN.md`, `README.md`, `README.zh-CN.md`, and `.github/workflows/ci.yml`.
- 新增`pipeline/notify_webhook.py`（支持HMAC-SHA256签名、`--dry-run`、429/5xx/超时退避重试，并接入`run_pipeline.py --webhook-url`）、`pipeline/mirror_check.py`（主从schema版本、行数容差与同步延迟巡检）以及`tests/test_fault_and_ops.py`故障注入与运维单测。

## 2026-12-15

- Updated `pipeline/change_detector.py` (`content_digest`) to prefer `source_hash` / `original_text` over translated body text so upstream translation reruns do not trigger false alerts.
- Updated `pipeline/summarize_local.py` (`strip_markdown`, default `max_tokens=1200`, `[:2000]` excerpts) for untruncated plain-text summaries.
- Added `pipeline/qa_proposals.py` (`find_matching_qa`, `build_qa_proposal_payload`) to match changed official URLs against owner-curated Q&A rows in SQLite and stage reviewable JSON proposals.
- 升级`pipeline/change_detector.py`优先比对英文原文哈希或原文字段避免翻译重跑误报；升级`pipeline/summarize_local.py`清洗Markdown语法并将默认生成上限提高至1200 tokens（前2000字窗口）；新增`pipeline/qa_proposals.py`支持按变更URL关联SQLite手工问答并生成待审核提案JSON。

## 2026-12-13

- Added `pipeline/proposals.py` (`ProposalStore`, `safe_article_path`) with deterministic pre-write guards (source-URL check, path containment, duplicate content and duplicate pending proposal rejection), automatic pre-apply filesystem snapshots, atomic `.md` writes, and snapshot rollback.
- Added `--proposals-dir` to `pipeline/run_pipeline.py` so modified upstream pages can stage `pending` review proposals in `manifest.json` without directly mutating `articles_dir`.
- 新增`pipeline/proposals.py`（`ProposalStore`、`safe_article_path`）：提供写前确定性守卫（来源链接校验、目录边界锁定、重复内容与重复提案拦截）、审批前自动整目录快照、原子写文件与快照回滚能力，并在`run_pipeline.py`增加`--proposals-dir`开关。
