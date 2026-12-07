# 贡献指南

欢迎对本项目进行改进。为保持仓库中立、通用、可独立落地，请遵循以下约定。

## 开发环境

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python main.py init-example      # 载入合成示例，无需联网
```

## 提交前检查

```bash
python -m compileall -q .
python scripts/dataset/validate_dataset.py -i examples/sample_documents.jsonl
python -m pytest tests/ -q
```

CI 会在 push / PR 时自动执行同样的检查。

## 约定

- **中立与通用**：结构模式、示例数据保持中立、通用，不绑定特定机构或写入政治立场表述。
- **代码与数据分离**：代码 MIT；真实数据不入库，见 `DATA_LICENSE.md`。新增示例必须为合成内容。
- **文档同步**：新增/修改 CLI 命令、API 端点时，同步更新 `README.md`、`SKILL.md`、`references/api_reference.md`。
- **检索实现**：全文检索以 FTS5 为准，改动需保证短词降级路径与测试覆盖。
- **提交信息**：使用简洁的动词开头（如 `fix:`, `feat:`, `docs:`）。

## 报告问题

通过 GitHub Issue 描述复现步骤、预期与实际行为、运行环境（Python/SQLite 版本）。
