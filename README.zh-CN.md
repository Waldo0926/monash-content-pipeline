# monash-content-pipeline

[![CI](https://github.com/Waldo0926/monash-content-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/Waldo0926/monash-content-pipeline/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![PDF](https://img.shields.io/badge/PDF-Gotenberg_Chromium-0ea5e9)
![License](https://img.shields.io/badge/License-MIT-0ea5e9)

[English](README.md) · **简体中文**

一组用于官方页面快照对比、本地大模型带出处中文变更摘要、Gotenberg HTML转PDF新生手册渲染，以及ComfyUI Flux加Pillow合成900x383公众号封面的Python工具脚本和串联CLI。

> **脱敏说明**：仓库中所有接口地址、样例快照与部署模板均使用占位域名（`example.edu`）与合成测试数据。

## 已实现与待办范围

这里整理了维护高校指南与公众号内容时用到的辅助脚本，当前状态如下：

已实现：

- **快照变更检测（`pipeline/change_detector.py`）**：优先基于英文原文哈希或原文字段（`source_hash`/`original_text`）比对，缺失时退回折叠空白后的标题与正文SHA-256，防止翻译润色与排版微调触发误报。
- **本地大模型带出处摘要（`pipeline/summarize_local.py`）**：调用本地OpenAI兼容接口为每个变动页面生成最多3条纯文本中文要点（内置`strip_markdown`清洗、默认`max_tokens=1200`、`[:2000]`正文窗口），并校验输出中包含原始官方链接。
- **受影响问答联动草案生成（`pipeline/qa_proposals.py`）**：按变更页面URL检索本地SQLite问答库中的`source='owner'`条目，输出适配下游人工审核队列的`{qa_id, reason, answer, url}` JSON提案。
- **手册HTML/PDF渲染（`pipeline/build_handbook_pdf.py`）**：将Markdown目录渲染为带封面与目录的A4 HTML文件，配置Gotenberg（`deploy/docker-compose.yml`）后可直接导出PDF。
- **公众号封面图生成（`pipeline/generate_cover.py`）**：通过`flock`加锁调用本地ComfyUI Flux生成无文字底图，在`finally`中调用`POST /free`释放显存，再用Pillow叠加中英文标题与标签输出900x383 JPEG。
- **一键串联入口（`pipeline/run_pipeline.py`）**：将快照diff、离线或LLM审核简报、手册HTML/PDF渲染串成一条命令，输出`manifest.json`（传入`--proposals-dir`时自动写入待审更新提案）。
- **人工审核提案与快照回滚（`pipeline/proposals.py`）**：写前校验来源链接与目标路径边界并拦截重复内容/重复提案；确认`approve`前先创建快照再原子写入`.md`文件，支持随时`rollback`恢复。
- **审核队列Webhook推送（`pipeline/notify_webhook.py`）**：将`manifest.json`与变更摘要封装为微信桥接或n8n可消费的JSON消息，支持可选`X-Pipeline-Signature`（HMAC-SHA256）签名、`--dry-run`以及针对`429`/5xx/超时的有限次指数退避重试（亦可通过`run_pipeline.py --webhook-url`触发）。
- **主库与只读镜像一致性巡检（`pipeline/mirror_check.py`）**：跨HTTP端点、SQLite文件或JSON清单核对`schema_version`/`alembic_head`、分表行数容差及同步延迟SLA，支持输出JSON或Markdown报告并在发现漂移时返回非零退出码。

[TODO.zh-CN.md](TODO.zh-CN.md)中的全部规划条目现已落地。

## 快速开始

```bash
# 1. 运行单元测试
python3 -m unittest discover -s tests -v

# 2. 用内置样例离线跑通整条流程（diff + 离线变更简报 + 手册HTML）
python3 -m pipeline.run_pipeline \
  --prev examples/snapshot_prev.json \
  --curr examples/snapshot_curr.json \
  --articles-dir examples/articles \
  --out-dir ./out

# 3. 单独运行各步骤脚本
python3 pipeline/change_detector.py \
  --prev examples/snapshot_prev.json \
  --curr examples/snapshot_curr.json \
  --out ./out/diff.json

python3 pipeline/build_handbook_pdf.py \
  --input-dir examples/articles \
  --html-out ./out/handbook.html

# 4. 生成900x383封面图（需要本地ComfyUI Flux与Pillow）
python3 pipeline/generate_cover.py \
  --title "新生入学清单" \
  --subtitle "关键日期与选课准备" \
  --badge "Campus Guide" \
  --out ./out/cover.jpg

# 5. 将变更简报写为待审核提案并查看/审批/回滚
python3 -m pipeline.run_pipeline \
  --prev examples/snapshot_prev.json \
  --curr examples/snapshot_curr.json \
  --articles-dir examples/articles \
  --out-dir ./out \
  --proposals-dir ./state
python3 -m pipeline.proposals --state-dir ./state list --status pending
```

## 文档索引

| 文档 | 英文 | 中文 |
| --- | --- | --- |
| 概览 | [README.md](README.md) | [README.zh-CN.md](README.zh-CN.md) |
| 范围与边界 | [docs/PROJECT_SCOPE.md](docs/PROJECT_SCOPE.md) | [docs/PROJECT_SCOPE.zh-CN.md](docs/PROJECT_SCOPE.zh-CN.md) |
| 系统架构 | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | [docs/ARCHITECTURE.zh-CN.md](docs/ARCHITECTURE.zh-CN.md) |
| 进度与待办 | [TODO.md](TODO.md) | [TODO.zh-CN.md](TODO.zh-CN.md) |
| 安全说明 | [SECURITY.md](SECURITY.md) | 无 |

## 许可协议

MIT，见[LICENSE](LICENSE)。
