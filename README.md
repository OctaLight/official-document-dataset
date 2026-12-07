# Official Document Intelligence Dataset

**面向公开文献的智能数据集与结构化分析服务**

为 AI / Agent 提供文档检索、结构分析、模式匹配和内容生成辅助能力。

---

## 核心能力

- 公开文献采集与标准化
- 文档元数据与主题分析
- 文档结构识别与结构模式提取
- 文献检索与相关内容推荐
- 基于主题和需求生成结构化文档大纲
- 为 AI / Agent 提供可调用的数据与结构能力

---

## 工作流程

```
公开文献
   ↓
采集与标准化
   ↓
元数据 / 主题 / 结构分析
   ↓
结构模式与知识组织
   ↓
检索与推荐
   ↓
AI / Agent
   ↓
文档大纲 / 正文输出
```

---

## 使用方式

仓库提供 CLI 和 API，可由 OpenCode、PI、Claude Code 或其他 AI Agent 调用。

例如输入：
- **主题**：人工智能产业高质量发展
- **需求**：形成工作部署类正式文档

系统可以返回：
- 文档类型
- 结构模式
- 推荐大纲
- 相关文献
- 参考证据

AI Agent 再基于这些结构与资料生成最终正文。

---

## 项目定位

本项目不是单纯的文献爬虫，也不是固定模板生成器，而是为 AI 文档生成提供：

> **数据 + 检索 + 结构 + 证据**

的基础能力。

结构模式来自公开文献样本分析，用于辅助 AI 进行文档组织和生成，不代表任何官方写作标准。

---

## 典型应用

- AI 文档生成
- Agent / MCP 知识能力
- RAG 数据源
- 公文结构分析
- 文献检索与知识组织
- 文档生成辅助

---

## 项目状态

当前版本已形成：

```
数据采集 → 数据处理 → 结构分析 → 检索
→ 结构推荐 → 大纲生成 → API / CLI 输出
```

可作为 AI / Agent 文档生成的基础数据与结构服务。

---

## 快速开始

### 环境要求

- Python 3.9+
- SQLite 3.34+（FTS5 trigram 检索需要；可用 `python -c "import sqlite3;print(sqlite3.sqlite_version)"` 确认）
- 依赖包见 `requirements.txt`（开发/测试见 `requirements-dev.txt`）

### 安装

```bash
pip install -r requirements.txt

# 开发或需要严格 Schema 校验时（含 jsonschema）
pip install -r requirements-dev.txt
```

> `jieba` 用于中文分词（关键词提取与短词检索降级）。缺失时会自动降级到
> 正则分词，链路仍可运行，但关键词与检索质量会下降。

### 首次运行（重要）

本仓库**不分发真实文献数据**（抓取产生的 `data/`、`*.jsonl`、`.db` 均被 `.gitignore` 排除），但内置了 5 条合成示例数据用于演示。新克隆后直接运行 `search` / `serve` 会因数据库不存在而失败。请先按以下任一方式准备数据：

**方式 A：使用内置示例数据（最快，无需联网）**

```bash
python main.py init-example      # 载入 examples/ 下的合成示例并构建索引
python main.py search --keywords "人工智能"   # 立即可以检索
```

**方式 B：抓取真实公开文献（需联网，耗时较长）**

```bash
python main.py full-pipeline --days 30   # 推荐：抓取 → 处理 → 索引一步到位

# 或分步执行：
python scripts/init_db.py        # 1. 初始化空索引库
python main.py crawl --days 30   # 2. 抓取 → data/raw/new_articles_<时间戳>.json
python main.py process           # 3. 处理（省略 --input 自动定位最新抓取产物）
python main.py index --input data/structured/documents.jsonl  # 4. 建索引
```

> 路径约定：抓取产物固定为 `data/raw/new_articles_<时间戳>.json`；`process` 省略 `--input` 时自动取最新一个，`--output` 只取文件名、数据集固定写入 `data/structured/`。若处理产出 0 篇文档，`process` 会直接报错退出（而非静默生成空数据集）。

> 示例数据为合成内容，仅用于演示结构；真实文献需按方式 B 抓取，并遵守 `DATA_LICENSE.md` 中的数据使用条款。

### 数据更新

项目提供了便捷的数据更新脚本，支持增量更新和全量抓取两种模式：

#### 增量更新（推荐日常使用）

```bash
# 使用Python脚本
python update.py                    # 增量更新近7天数据
python update.py --days 30          # 增量更新近30天数据

# 使用Shell脚本（Linux/Mac）
./update.sh                         # 增量更新近7天数据
./update.sh --days 30               # 增量更新近30天数据

# 使用批处理脚本（Windows）
update.bat                          # 增量更新近7天数据
update.bat --days 30                # 增量更新近30天数据
```

#### 全量抓取

```bash
# 仅抓取文章索引
python update.py --full

# 抓取文章索引和正文内容
python update.py --full --details

# 使用其他脚本
./update.sh --full
update.bat --full --details
```

### 使用检索服务

```bash
# 关键词搜索
python main.py search --keywords "人工智能"

# 按分类搜索
python main.py search --category "国内"

# 推荐结构
python main.py recommend --title "关于推进XX工作的重要指示"
```

### 生成文档大纲

```bash
# 基于主题生成大纲
python main.py outline --topic "人工智能产业高质量发展"

# 指定文档类型
python main.py outline --topic "人工智能产业高质量发展" --doc-type "讲话"

# 保存大纲到文件
python main.py outline --topic "人工智能产业高质量发展" --output outline.json
```

### 启动API服务

```bash
python main.py serve --port 8000
```

API端点（共 8 个，详见 `references/api_reference.md`）：
- `GET /` - 服务信息
- `POST /api/search` - 结构化检索
- `GET /api/documents/{doc_id}` - 获取文档详情
- `GET /api/documents/{doc_id}/related` - 获取相关文档
- `POST /api/recommend/structure` - 推荐文档结构
- `GET /api/statistics` - 统计数据
- `GET /api/themes/{theme}` - 按主题检索
- `POST /api/generate/outline` - 生成文档大纲

---

## 许可与数据来源

- **代码**：MIT License（见 `LICENSE`）。
- **数据**：抓取自人民网、共产党员网、求是网等公开来源，版权归原权利人所有。数据不随仓库分发，仅供研究与非商业使用；使用条款见 `DATA_LICENSE.md`。
- 结构模式由公开文献样本分析得出，用于辅助文档组织，不代表任何官方写作标准。

---

## 项目结构

```
main.py                  CLI 统一入口（crawl/process/index/serve/search/recommend/outline/init-example）
api/server.py            FastAPI 服务（8 个端点，lifespan 初始化，CORS 白名单）
config/sources.yaml      数据源与分类配置
pyproject.toml           包元数据、依赖、pytest / ruff 配置
.gitattributes           行尾归一化（保证 update.sh 在 Linux/macOS 可执行）
scripts/
  crawler/               抓取（增量/全量/分类/详情）
  parser/                HTML 清洗、文本标准化、元数据提取
  analyzer/              结构分析、主题/关键词提取、模式挖掘
  dataset/               数据集构建、FTS5 索引、校验（含 --strict Schema 校验）
  service/               检索、结构推荐、大纲生成、类型推断（doc_types.py）
schemas/                 文档/模式/结构 JSON Schema
knowledge/patterns/      8 种结构模式定义（含 summary_v1 工作总结）
references/              API / 数据流程 / 数据格式文档
examples/                合成示例数据（开箱验证用，随仓库分发）
tests/                   测试套件（pytest）
.github/workflows/       CI 与定时增量更新
```

> **未接入 CLI/API 的独立脚本**：`scripts/crawler/fetch_12371.py`、`fetch_qstheory.py`、
> `fetch_jhsjk_party.py`、`parse_existing_html.py`、`scripts/processor/process_12371.py`、
> `process_qstheory.py`、`scripts/checker/check_12371.py`、`scripts/analyzer/pattern_miner.py`、
> `scripts/update_patterns.py` 是面向特定数据源的一次性/实验性脚本，可独立运行但没有被
> `main.py` 编排。其中 `process_12371.py` / `process_qstheory.py` 产出的 `id` 使用
> `md5(url)[:16]`，不满足 `document.schema.json` 的 `^people_\d{8}_\d+$` 约束 ——
> 若要用它们生成正式数据集，需先对齐 ID 生成规则（见 `build_dataset._generate_id`）。

开发、测试与提交规范见 `CONTRIBUTING.md`；版本变更见 `CHANGELOG.md`。
