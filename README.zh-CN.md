# monash-content-pipeline（多端单一数据源内容监控与自动化手册流水线）

[![CI](https://github.com/Waldo0926/monash-content-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/Waldo0926/monash-content-pipeline/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![PDF](https://img.shields.io/badge/PDF-Gotenberg_Chromium-0ea5e9)
![Source](https://img.shields.io/badge/Model-Single_Source_of_Truth-16a34a)
![License](https://img.shields.io/badge/License-MIT-0ea5e9)

[English](README.md) · **简体中文**

一套面向**四端共享同一套知识库**（海外主站、国内备案只读站、微信小程序、微信问答机器人）的事件驱动内容自动化流水线：涵盖官方页面归一化变更检测、基于本地大模型的带出处中文摘要、基于 ComfyUI Flux 与 Pillow 的 900x383 公众号封面图生成（`pipeline/generate_cover.py`），以及通过 Gotenberg 自动渲染打印级《新生指南 PDF 手册》。

> **脱敏说明**：本仓库中的所有接口地址、样例页面和部署模板均使用占位域名（`example.edu`）与合成样例数据，不包含生产凭据或受版权保护的第三方原文镜像。

---

## 核心痛点与设计思路

当同一个高校学生信息服务同时以 **海外主站 + 国内备案站 + 微信小程序 + 微信公众号机器人 + 新生 PDF 手册** 五种形态服务用户时，手工维护很容易遇到两个问题：

1. **政策静默变动**：学费、校历（Census Date）、签证费和交换项目名额悄然更新，人工难以高频巡检数千个页面。
2. **多端内容分叉**：手动把更新复制到网站、公众号和 PDF 手册容易导致各端说法不一致。

本流水线坚持**单一数据源（Single Source of Truth）**原则：先做归一化哈希变更检测 → 调用本地 OpenAI 兼容大模型生成带原文出处的中文变更要点供人工审核 → 按需生成无字形乱码的 900x383 封面图（`pipeline/generate_cover.py`）并自动将最新精选攻略通过 Gotenberg 渲染成精美 PDF 手册（`pipeline/build_handbook_pdf.py`）。

---

## 快速开始

```bash
# 1. 运行自动化单元测试
python3 -m unittest discover -s tests -v

# 2. 对比两次快照并输出结构化变更报告
python3 pipeline/change_detector.py \
  --prev examples/snapshot_prev.json \
  --curr examples/snapshot_curr.json \
  --out ./out/diff.json

# 3. 将精选攻略渲染为打印级 HTML（配置 Gotenberg 后可直接输出 PDF）
python3 pipeline/build_handbook_pdf.py \
  --input-dir examples/articles \
  --html-out ./out/handbook.html

# 4. 生成 900x383 公众号封面图（需要本地 ComfyUI Flux 服务与 Pillow）
python3 pipeline/generate_cover.py \
  --title "新生入学清单" \
  --subtitle "关键日期与选课准备" \
  --badge "Campus Guide" \
  --out ./out/cover.jpg
```

---

## 文档导航

| 文档 | 英文 | 中文 |
|---|---|---|
| 项目概览 | [README.md](README.md) | [README.zh-CN.md](README.zh-CN.md) |
| 需求范围与边界 | [docs/PROJECT_SCOPE.md](docs/PROJECT_SCOPE.md) | [docs/PROJECT_SCOPE.zh-CN.md](docs/PROJECT_SCOPE.zh-CN.md) |
| 系统架构 | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | [docs/ARCHITECTURE.zh-CN.md](docs/ARCHITECTURE.zh-CN.md) |
| 开发进度与待办 | [TODO.md](TODO.md) | [TODO.zh-CN.md](TODO.zh-CN.md) |
| 安全规范 | [SECURITY.md](SECURITY.md) | 无 |
| AI 协作规范 | [AGENTS.md](AGENTS.md) | 无 |

## 开源许可

MIT，详见 [LICENSE](LICENSE)。
