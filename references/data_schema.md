# 官方文献数据结构说明

## 文档Schema

每个文档包含以下核心字段：

| 字段 | 类型 | 说明 |
|------|------|------|
| id | string | 文档唯一标识 |
| title | string | 文档标题 |
| date | string | 发布日期 (YYYY-MM-DD) |
| source | string | 来源网站 |
| source_url | string | 原文链接 |
| category | string | 分类 (最新/国内/国际/讲话等) |
| document_type | string | 文档类型 (讲话/会议/考察等) |
| domains | array | 领域标签 |
| subjects | array | 主题列表 |
| keywords | array | 关键词 |
| themes | array | 论述主题 |
| structure | object | 结构分析结果 |
| content | string | 标准化内容（仅存在于 `.jsonl`；**索引库不存正文**，只存 `content_length`） |
| content_hash | string | 内容哈希（SHA256） |

### 枚举字段的取值来源

Schema 的 enum 必须与代码实际产出保持一致，否则真 Schema 校验会失败：

| 字段 | 取值来源 | 说明 |
|------|----------|------|
| `source` | 详情页识别 → `config/sources.yaml` 的 `default_source` → `DatasetBuilder._resolve_source()` 域名回退 | 含 `12371.cn` / `qstheory.cn` 两个独立数据源；`未知来源` 为最后兜底 |
| `document_type` | `extract_metadata._extract_doc_type()` | 含 `指示` |
| `document_subtype` | `extract_metadata._extract_doc_subtype()` | 无法判定时为空字符串，不再产出 enum 外的 `一般` |
| `structure.sections[].type` | `structure_analyzer._classify_section()` | 含 `main_body` |
| `themes[].role` | `topic_extractor._determine_theme_role()` 与 `extract_themes()` | 英文值来自 `_determine_theme_role`，`sub_theme` 为高频词候选主题 |

> 校验方式：`python scripts/dataset/validate_dataset.py -i <file> --strict`（需 `jsonschema`，见 `requirements-dev.txt`）。
> 不带 `--strict` 时只检查必填字段与 URL 前缀，**发现不了 enum / pattern 漂移**。

## 结构模式

项目定义了 8 种常见文档结构模式（定义文件位于 `knowledge/patterns/*.json`）：

### instruction_v1 - 指示类文档
```
结构: 背景 → 判断 → 要求 → 任务 → 保障
```

### speech_v1 - 讲话类文档
```
结构: 开场 → 背景 → 主体 → 要求 → 结尾
```

### meeting_v1 - 会议报道
```
结构: 基本信息 → 会议内容 → 决定 → 出席人员
```

### inspection_v1 - 考察调研
```
结构: 行程 → 内容 → 指示要求
```

### article_v1 - 重要文章
```
结构: 标题 → 导语 → 主体 → 总结
```

### congratulatory_letter_v1 - 贺信/函电
```
结构: 称谓 → 背景 → 祝贺内容 → 期望与祝愿
```

### foreign_affairs_v1 - 外事/出访
```
结构: 行程 → 会见/会谈 → 合作成果 → 意义展望
```

### summary_v1 - 工作总结
```
结构: 基本情况 → 主要工作及成效 → 存在问题 → 下一步打算
```
适用月度/季度/年度总结，党建/行政/业务均可套用；结构中立通用，不绑定具体机构。
`recommend` 与 `outline` 通过 `doc_types.infer_doc_type()` 识别"总结/工作总结/述职/小结/工作汇报"等标题并匹配该模式。

> 模式由公开文献样本统计得出，用于辅助文档组织与生成，不代表任何官方写作标准。

## 检索能力

支持多种检索方式：

1. **关键词搜索** - 在标题和内容中搜索
2. **分类筛选** - 按最新/国内/国际筛选
3. **类型筛选** - 按讲话/会议/考察等筛选
4. **领域筛选** - 按经济/政治/文化等筛选
5. **日期范围** - 按时间范围筛选
6. **主题搜索** - 按主题/概念搜索
7. **相关文档** - 基于关键词推荐相关文档

## 数据文件

> 以下数据为**运行时生成**，已加入 `.gitignore`，不会提交到 Git 仓库。

- `data/structured/all_documents.jsonl` - 合并后的完整数据集（生成自 `build_dataset.py`）
- `data/indexes/document_index.db` - SQLite检索索引（生成自 `build_index.py`）
- `knowledge/patterns/*.json` - 结构模式定义（Git 版本库中的静态数据）

```bash
# 首次运行后会生成以下目录
mkdir -p data/raw data/structured data/indexes
```
