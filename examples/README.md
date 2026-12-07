# 示例数据

本目录的 `sample_documents.jsonl` 为**合成示例内容**，用于：

- 新克隆仓库后快速验证检索/API/大纲链路是否可用（无需联网抓取）
- 单元测试与开发调试

运行方式：

```bash
python main.py init-example
python main.py search --keywords "人工智能"
python main.py serve --port 8000   # 再访问 GET /api/statistics
```

示例数据不含任何真实文献正文，字段与 `schemas/document.schema.json` 一致。
真实文献数据请通过 `main.py crawl` 流程抓取，并遵守 `DATA_LICENSE.md`。
