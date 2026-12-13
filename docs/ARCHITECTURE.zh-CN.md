# 系统架构设计

## 1. 四端单一数据源协同模型

1. **权威主库（海外主站 VPS）**：存储解析后的课程手册、官方指南、译文与精校 FAQ。
2. **国内备案只读站 + 微信小程序（ICP 备案云主机）**：定时接收主库只读同步快照，既满足小程序合法域名与 ICP 备案合规要求，又避免多处重复维护内容。
3. **微信问答机器人**：查询主站接口与同步知识块索引，并坚持逐字摘录校验。
4. **本地算力工作站（本流水线）**：利用本地非机房宽带执行礼貌采集，完成变更检测、本地 GPU 大模型中文摘要、ComfyUI Flux + Pillow 封面图生成与 Gotenberg 新生手册 PDF 编译。

## 2. 抗噪声变更检测

原始网页每次抓取都会因时间戳、资源指纹而变化。`pipeline/change_detector.py` 对正文做空白归一化后仅对核心正文与受控字段计算 SHA-256 哈希，只输出真正的新增（`added`）、移除（`removed`）与实质修改（`modified`）。

## 3. 带溯源约束的摘要、封面生成与 PDF 编译

- `pipeline/summarize_local.py`：`validate_grounded_brief` 会校验摘要非空且包含对应页面的权威出处 URL；若模型输出遗漏该链接，`summarize_change` 会自动在末尾追加 `官方出处：<url>`。
- `pipeline/generate_cover.py`：分两阶段生成 900x383 公众号封面图。先在 GPU 文件锁保护下向本地 ComfyUI 提交无文字背景 Flux.1-schnell 工作流并在 `finally` 中调用 `POST /free` 及时释放显存，再通过 Pillow（`composite_cover`）裁切、叠加渐变遮罩，并按 `draw.textbbox` 精确排版徽章胶囊、主副标题，避免 AI 生成中文字体乱码。
- `pipeline/build_handbook_pdf.py`：将精选 Markdown 章节渲染为支持 `@page` 页眉页脚与分页控制的打印级 HTML，配置 `--gotenberg-url` 后一键调用 Gotenberg 输出 PDF。
- `pipeline/proposals.py`：提供受控审核队列（`ProposalStore`），`run_pipeline(..., proposals_dir=...)` 会将变更简报先落盘为 `pending` 状态提案而不直接改动手册源文件。审批应用前先校验路径安全（`safe_article_path`）、来源 URL 溯源与重复内容哈希，自动为 `articles_dir` 建立完整前置快照后再原子写入，支持通过 `rollback_snapshot` 一键恢复。
