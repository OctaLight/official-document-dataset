# 变更日志

本文件记录仓库的重要变更，格式参考 Keep a Changelog。

## [1.1.0] - 2026-12-07

### 新增
- `python main.py init-example`：用内置合成示例快速构建索引，解决新克隆无数据无法验证的问题
- `examples/sample_documents.jsonl`：5 条合规合成示例（不含真实文献正文）
- `DATA_LICENSE.md`：明确代码 MIT 与数据使用限制的边界，恢复来源署名
- `requirements-dev.txt`、`tests/test_pipeline.py`（6 项冒烟测试）、`.github/workflows/ci.yml`
- API root 端点清单补全至 8 个；新增 CORS 白名单环境变量 `ODDS_CORS_ORIGINS`、测试隔离变量 `ODDS_TEST_DB`

### 变更
- 检索引擎升级为 SQLite FTS5 + trigram（中文子串匹配），短词/异常自动降级 LIKE；`api/server.py` 改用 lifespan 替代已弃用的 `on_event`
- 检索服务改为每次调用独立连接 + `try/finally` 关闭，消除并发竞态与连接泄漏；无数据库时优雅返回空结果而非 500
- 文档不一致性修复：README 数据引导与许可章节、SKILL.md 文本/路径/版权说明、data_schema.md 模式补至 7 种、api_reference.md 运行时说明
- `_generate_id` 改用定长可读 ID；日期缺失时用采集日/处理日而非哈希伪造日期，避免污染统计
- 从 `requirements.txt` 移除未使用的 python-dotenv
- 数据集校验器接入 `build_dataset.py` 主流程

### 修复
- README 与 API 文档端点数量不一致（7 vs 8）
- `main.py` 中 `__import__('json')` 冗余写法；`crawl --output` 参数提示

## [1.0.0] - 2026-09-26

- 初始版本：数据采集 → 处理 → 结构分析 → 索引 → 检索/推荐/大纲全链路；CLI、FastAPI、Agent Skill 文档。
