# TODO / 待办清单

## 已完成
- [x] 确立四端单一数据源协同架构（海外主站、国内备案站+小程序、微信机器人、PDF 新生手册）
- [x] 实现抗噪声归一化哈希变更检测器（`pipeline/change_detector.py`）
- [x] 实现带出处链接校验的本地大模型变更摘要器（`pipeline/summarize_local.py`）
- [x] 实现对接 Gotenberg 的 Markdown→HTML→PDF 新生手册生成器（`pipeline/build_handbook_pdf.py`）
- [x] 补齐自动化单元测试与 GitHub Actions CI

## 接下来
- [x] 接入 ComfyUI（Flux）统一风格公众号封面图生成模板（`pipeline/generate_cover.py`）
- [x] 新增带前置守卫、应用前快照与回滚能力的待审提案队列（`pipeline/proposals.py`、`run_pipeline.py --proposals-dir`）
- [x] 增加英文源哈希防误报对比、纯文本摘要清洗与SQLite问答联动提案生成器（`pipeline/qa_proposals.py`）
- [x] 增加审核队列推送通知（将每日变更摘要推至微信 / n8n 人工复核：`pipeline/notify_webhook.py`、`run_pipeline.py --webhook-url`）
- [x] 补充主库与国内只读镜像的数据迁移版本一致性巡检脚本（`pipeline/mirror_check.py`）
