# Changelog

## 2026-12-13

- Added `pipeline/proposals.py` (`ProposalStore`, `safe_article_path`) with deterministic pre-write guards (source-URL check, path containment, duplicate content and duplicate pending proposal rejection), automatic pre-apply filesystem snapshots, atomic `.md` writes, and snapshot rollback.
- Added `--proposals-dir` to `pipeline/run_pipeline.py` so modified upstream pages can stage `pending` review proposals in `manifest.json` without directly mutating `articles_dir`.
- 新增`pipeline/proposals.py`（`ProposalStore`、`safe_article_path`）：提供写前确定性守卫（来源链接校验、目录边界锁定、重复内容与重复提案拦截）、审批前自动整目录快照、原子写文件与快照回滚能力，并在`run_pipeline.py`增加`--proposals-dir`开关。
