# 变更日志

本文件记录仓库的重要变更，格式参考 Keep a Changelog。

## [1.2.2] - 2026-12-07

### 新增
- **`summary_v1` 工作总结模式**：模式库从 7 种增至 8 种。结构为「基本情况 → 主要工作及成效 → 存在问题 → 下一步打算」，中立通用、不绑定具体机构，适用于月度/季度/年度、党建/行政/业务各类总结。
- `doc_types.TYPE_KEYWORDS` 新增"总结"类型（含总结/工作总结/述职/小结/工作汇报），置于最前以保证 "XX单位2026年12月党建工作总结" 等标题优先命中；recommend 与 outline 共用该推断，结果一致。
- `document_type` enum 补入"总结"；`document_builder` 标题前缀与 `explanation` 段落提示同步适配；`structure.schema.json` 的 section_type enum 补入 `main_body`（与 document.schema.json 对齐）。

### 文档与验证
- README / SKILL.md / references/data_schema.md 的模式数量更新为 8，并补充 summary_v1 说明。
- 新增 `test_summary_v1_pattern_is_recognized`：覆盖模式文件 schema 合规、类型推断、enum 容纳、recommend 与 outline 全链路识别及四段结构。

## [1.2.1] - 2026-12-07

### 修复（遗留路径漂移）
- **`full-pipeline` 仍必然 `FileNotFoundError`**：1.2.0 只修了 `update-data.yml` 中的产物定位，`main.py` 的 `full-pipeline` 却仍硬编码 `data/raw/index/all_articles.json`（`crawl` 从不生成该路径），README 方式 B 与 CLI 帮助示例也指向同一错误路径。新增 `find_latest_raw_file()` 统一定位 `data/raw/new_articles_<时间戳>.json`，并兼容旧 `all_articles.json` 作为回退
- `process --input` 改为可选：省略时自动定位最新抓取产物，避免用户必须手抄时间戳文件名
- README / SKILL.md / CLI help 的路径描述与实际产物对齐；`crawl --output` 明确标注为兼容保留参数

### 验证
- 新增 `test_find_latest_raw_file_prefers_new_articles` 回归测试（15 项测试全部通过）
- strict 校验 5/5 合规；端到端 `raw → build_dataset → strict validate` 实测 2/2 合规

## [1.2.0] - 2026-12-07

### 修复（阻断级）
- **`crawl → process` 主链路此前产出 0 篇文档**：`keyword_extractor.py` 顶层 `import jieba` 未列入依赖，且 `_jieba_tokenize` 把 `jieba.cut()` 产出的 `str` 当成 `(word, flag)` 元组解包，任何文本都抛 `ValueError`；`build_dataset` 的 `except: continue` 又把它吞掉，日志还打印 "validation passed: 0/0 valid"。改用 `jieba.posseg.cut()`（显式 import 子模块），并把 `jieba` 写入依赖
- **处理失败不再静默**：`build_dataset` 记录每篇失败的完整 traceback；有输入但产出 0 篇时抛 `RuntimeError`，原始数据为空时抛 `ValueError`
- **输出路径矛盾**：`full-pipeline` 传裸文件名导致数据集落到仓库根目录、与后续 `index` 读取路径不一致；`--output` 的目录部分此前被静默丢弃。现统一由 `DatasetBuilder` 收敛到 `data/structured/`
- **`update-data.yml` 定时任务从不校验**：workflow 检查 `data/structured/all_documents.jsonl`，而 `update.py` 只抓取、产物是 `data/raw/new_articles_<时间戳>.json`，校验步骤永久跳过。现改为定位实际产物并跑通 `process → validate`

### 修复（Schema 与数据一致性）
- `document_type` enum 补齐 `指示`（项目自身的一等公民类型，`instruction_v1` 与类型推断都在用，enum 却漏了）
- `structure.sections[].type` 补齐 `main_body`；`themes[].role` 补齐 `TopicExtractor` 实际输出的 `core_goal`/`general_requirement`/`basic_principle`/`key_task`/`guarantee`/`sub_theme`/`related_topic`
- `document_subtype` 不再产出 enum 外的 `一般`（无法判定时置空）；`extract_metadata._extract_doc_subtype` 改为返回 `一般讲话`/`一般指示`
- `source` 新增 `人民网`（站点级默认值）与 `未知来源`（域名兜底），并容纳 `12371.cn`/`qstheory.cn` 两个独立数据源；新增 `DatasetBuilder._resolve_source()` 按链接域名回退，杜绝空 `source` 触发必填校验失败
- `full_crawl` 在详情页未识别出媒体时落上 `config/sources.yaml` 的 `default_source`
- `validate_dataset.py` 新增 `--strict`（真 JSON Schema 校验，含 `Draft7Validator.check_schema`），并在存在不合规文档时返回非零退出码（此前无论多少错误都返回 0）

### 修复（检索）
- **短词降级路径此前无法命中正文**：`documents` 表不存正文，降级只匹配标题；现同时匹配 `keywords` 字段与 legacy 词条表
- **`fulltext_index` 滑窗切词产生跨词垃圾词条**（`re.findall(r'[\u4e00-\u9fff]{2,4}')` 造出 "工智能产"、"发展加强" 等假词，并写入无关文档造成误命中）。改用 jieba 真实分词，jieba 缺失时降级为「按标点切句 + 句内窗口」，并去重
- 明确记录 SQLite trigram 的设计限制：查询需 ≥3 字符，2 字词（"乡村"/"人工"）永远无法走 FTS，必须由降级路径兜住
- `search_by_theme` 的 `total` 改为匹配总数（此前返回 limit 截断后的数量，与 `search()` 语义不一致）
- `GET /api/documents/{id}/related` 对不存在的文档返回 404、索引库未构建返回 503（此前统一透传成 200 + `{"error": ...}`）

### 新增
- `scripts/service/doc_types.py`：文档类型推断的单一事实来源。此前 `StructureRecommendationService` 与 `DocumentOutlineBuilder` 各维护一份关键词表，同一标题走 recommend 与 outline 会推出不同类型（如 "关于推进人工智能产业发展" 分别得到 `其他` 与 `讲话`）
- `main.py outline` 接入检索服务：此前 `related_documents` 与 `evidence` 恒为空，而 README/SKILL.md 承诺大纲包含"相关文献"与"参考证据"
- `pyproject.toml`：包元数据、依赖（含 `jieba`）、dev extra（含 `jsonschema`）、pytest 与 ruff 配置
- `.gitattributes`：统一行尾。此前 `update.sh` 以 CRLF 提交，shebang 变成 `#!/bin/bash\r`，在 Linux/macOS 上 `./update.sh` 直接失败
- 测试从 6 项增至 14 项，新增：示例数据的真 Schema 校验、`raw → build_dataset` 端到端产出与合规性、全失败时抛错、类型推断共享一致性、短词降级命中、`search_by_theme` 的 total 语义、related 端点 404/503
- CI 新增 `Validate example dataset against JSON Schema` 步骤；`requirements-dev.txt` 声明 `jsonschema`
- `.gitignore` 例外从 `!examples/sample_documents.jsonl` 放宽为 `!examples/**/*.jsonl`，避免后续新增夹具重复踩坑

## [1.1.1] - 2026-12-07

### 修复
- 将 `examples/sample_documents.jsonl` 纳入版本管理（此前被 `.gitignore` 的 `*.jsonl` 排除，导致 CI 的 `Validate example dataset` 步骤与 `tests/` 中 4 项测试因 `FileNotFoundError` 失败，仓库 CI 处于红灯状态）
- README 修正"不包含数据文件"的过时描述

> 注：1.1.0 中"5 条合规合成示例"的描述在当时并不成立 —— 经真 Schema 校验，其中 3 条存在 enum 违规（`document_type: 指示`、两处 `structure.sections[].type: main_body`）。根因是 `jsonschema` 未被声明为依赖，内置 `DatasetValidator` 只查必填字段。已在 1.2.0 修正。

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
