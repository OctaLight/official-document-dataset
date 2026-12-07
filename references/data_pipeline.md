# 数据处理流程

## 数据采集

### 支持的数据源

1. **jhsjk.people.cn** - 习近平系列重要讲话数据库
   - URL: https://jhsjk.people.cn/
   - 分类: 最新、国内、国际、讲话、指示、活动、重要讲话、重要文章

2. **12371.cn** - 共产党员网
   - URL: https://www.12371.cn/special/xxzd/
   - 分类: 重要讲话(jh)、各项工作(wk)、理论学习(ls)、时政热点(zs)、hxnr

3. **qstheory.cn** - 求是网
   - URL: https://www.qstheory.cn/cpc/
   - 分类: CPC党建内容

### 抓取脚本

```bash
# 增量更新（推荐日常使用）
python scripts/crawler/update_recent.py --days 7

# 全量抓取
python scripts/crawler/full_crawl.py --max-pages 50

# 通过 update.py 统一入口
python update.py --days 30        # 增量更新近30天数据
python update.py --full           # 全量抓取文章索引
python update.py --full --details # 全量抓取并获取文章正文
```

## 数据处理流程

```
Raw HTML
    ↓
clean_html.py - HTML清洗
    ↓
normalize_text.py - 文本标准化
    ↓
extract_metadata.py - 元数据提取
    ↓
structure_analyzer.py - 结构分析
    ↓
topic_extractor.py - 主题提取
    ↓
keyword_extractor.py - 关键词提取
    ↓
build_dataset.py - 构建数据集
    ↓
build_index.py - 构建检索索引
```

## 数据格式

### 原始数据
- 位置: `data/raw/`
- 格式: HTML + JSON索引

### 结构化数据
- 位置: `data/structured/`
- 格式: JSONL (每行一个JSON对象)

### 检索索引
- 位置: `data/indexes/`
- 格式: SQLite数据库

## 关键脚本

| 脚本 | 功能 |
|------|------|
| `scripts/crawler/update_recent.py` | 增量更新 - 抓取近N天新文章 |
| `scripts/crawler/full_crawl.py` | 全量抓取 - 按年份分页抓取所有文章 |
| `scripts/crawler/base_crawler.py` | 爬虫基类 - HTTP请求、解析、存储 |
| `scripts/parser/clean_html.py` | HTML清洗 |
| `scripts/parser/extract_metadata.py` | 元数据提取 |
| `scripts/analyzer/structure_analyzer.py` | 结构分析 |
| `scripts/dataset/build_dataset.py` | 数据集构建 |
| `scripts/dataset/build_index.py` | 索引构建（FTS5 + legacy 词条表） |
| `scripts/dataset/validate_dataset.py` | 数据集校验（`--strict` 走真 JSON Schema） |
| `scripts/service/search.py` | 检索服务 |
| `scripts/service/doc_types.py` | 文档类型推断（recommend 与 outline 共用） |
| `scripts/service/document_builder.py` | 大纲生成 |
| `update.py` | 统一入口 - 调用 update_recent.py 或 full_crawl.py |

## 数据合并

所有数据源最终合并到:
- `data/structured/documents.jsonl` - 完整数据集（由 `main.py process` / `full-pipeline` 生成）
- `data/indexes/document_index.db` - 检索索引（由 `main.py index` 生成）

> 路径约定：`DatasetBuilder` 只取 `--output` 的**文件名**，数据集固定写入 `data/structured/`。
> 早期实现里 `full-pipeline` 传裸文件名会让数据集落到仓库根目录，与后续 `index` 读取路径不一致。

## 检索实现说明

索引层同时维护两套结构：

1. **FTS5（`documents_fts`，trigram 分词）** —— 主力检索路径。
   注意 SQLite trigram 的**设计限制：查询词需 ≥3 个字符**，
   因此 "乡村"、"人工" 这类二字词走 FTS 永远 0 命中。
2. **legacy 词条表（`fulltext_index`）** —— 短词（1-2 字）与 FTS 不可用时的降级路径，
   同时匹配 `documents.title`、`documents.keywords` 与本表词条。

`documents` 表**不存储正文**（仅存 `content_length`），所以正文命中完全依赖 `fulltext_index`。
该表的词条由 jieba 真实分词生成；jieba 缺失时降级为「按标点切句 + 句内 2/3 字窗口」。
早期实现用 `re.findall(r'[一-鿿]{2,4}')` 做全文滑窗，会造出
"工智能产"、"发展加强" 这类跨词假词并写入无关文档，造成检索误命中。
