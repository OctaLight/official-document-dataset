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
python scripts/dataset/validate_dataset.py -i examples/sample_documents.jsonl --strict
python -m pytest tests/ -q
```

CI 会在 push / PR 时自动执行同样的检查。

**`--strict` 不是可选项。** 内置 `DatasetValidator` 只检查必填字段与 URL 前缀，
无法发现 `schemas/*.json` 的 enum 与代码实际产出之间的漂移。历史上正是这个盲区
让 `document_type` enum 漏掉 `指示`、`document_subtype` 产出 enum 外的 `一般`、
`themes[].role` 与 `TopicExtractor` 输出不一致等问题长期潜伏。
修改任何 enum 字段或分析器输出时，必须同时跑 `--strict` 与测试。

## 约定

- **中立与通用**：结构模式、示例数据保持中立、通用，不绑定特定机构或写入政治立场表述。
- **代码与数据分离**：代码 MIT；真实数据不入库，见 `DATA_LICENSE.md`。新增示例必须为合成内容。
- **文档同步**：新增/修改 CLI 命令、API 端点时，同步更新 `README.md`、`SKILL.md`、`references/api_reference.md`。
- **检索实现**：全文检索以 FTS5 为准。注意 SQLite trigram 要求查询词 ≥3 字符，
  二字词必须由降级路径（`title` / `keywords` / `fulltext_index`）兜住；改动需保证测试覆盖。
- **失败不静默**：数据处理链路不允许 `except: continue` 后继续宣称成功。
  新增处理步骤时，保证"有输入却产出 0 篇"会显式失败。
- **行尾**：仓库通过 `.gitattributes` 统一为 LF（`*.bat` 除外）。提交前确认
  `update.sh` 等 shell 脚本没有变成 CRLF，否则 shebang 会带上 `` 而无法执行。
- **提交信息**：使用简洁的动词开头（如 `fix:`, `feat:`, `docs:`）。

## 报告问题

通过 GitHub Issue 描述复现步骤、预期与实际行为、运行环境（Python/SQLite 版本）。
