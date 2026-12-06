# 项目范围与需求说明

## 1. 核心目标
1. 自动识别高校官网政策、学费、校历与交换项目页面的实质性变化，屏蔽页面构建哈希与导航栏噪声。
2. 利用本地 OpenAI 兼容大模型零成本生成带出处链接的中文变更摘要，交由人工审核后再发布。
3. 通过 Gotenberg 将精选学生指南自动编译为带版本号与目录的打印级 PDF《新生手册》。
4. 确保海外主站、国内 ICP 备案只读站、微信小程序与微信问答机器人始终对齐同一套单一数据源。

## 2. 纳入范围
- 归一化哈希与变更检测引擎（`pipeline/change_detector.py`）。
- 带原文出处校验的本地大模型摘要工具（`pipeline/summarize_local.py`）。
- Markdown → 打印级 HTML → Gotenberg PDF 构建器（`pipeline/build_handbook_pdf.py`）。
- ComfyUI Flux + Pillow 900x383 封面图生成器（`pipeline/generate_cover.py`）。
- Gotenberg Docker Compose 编排模板（`deploy/docker-compose.yml`）。
- 基于合成数据的自动化单元测试与 GitHub Actions CI。

## 3. 明确不做
- 未经人工审核直接自动群发微信公众号文章。
- 镜像受版权保护的课件或校内二进制附件。
- 绕过 `robots.txt` 或高并发暴力抓取。
