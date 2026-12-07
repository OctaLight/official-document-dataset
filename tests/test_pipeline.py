"""冒烟测试：验证示例数据、FTS5 检索、降级、API 端点与结构生成。"""
import json
import os
import sqlite3
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def sample_docs():
    p = ROOT / 'examples' / 'sample_documents.jsonl'
    return [json.loads(line) for line in p.read_text(encoding='utf-8').splitlines() if line.strip()]


def test_schema_conformant_ids():
    import re
    for doc in sample_docs():
        assert re.match(r'^people_\d{8}_\d+$', doc['id']), doc['id']
        assert re.match(r'^\d{4}-\d{2}-\d{2}$', doc['date'])


def test_dataset_validator():
    import sys
    sys.path.insert(0, str(ROOT))
    from scripts.dataset.validate_dataset import DatasetValidator
    results = DatasetValidator(ROOT / 'schemas' / 'document.schema.json').validate(sample_docs())
    assert results['invalid'] == 0, results['errors']


def test_fts5_index_and_search(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT))
    from scripts.dataset.build_index import IndexBuilder
    from scripts.service.search import DocumentSearchService

    docs = sample_docs()
    IndexBuilder(tmp_path).build_index(docs)

    svc = DocumentSearchService(tmp_path / 'indexes' / 'document_index.db')
    assert svc._fts_available()
    assert svc.get_statistics()['total_documents'] == len(docs)

    hits = svc.search(keywords='人工智能', limit=5)
    assert hits['result']['total'] >= 1
    assert any('人工智能' in d['title'] for d in hits['result']['documents'])

    # 短词降级 LIKE
    short = svc.search(keywords='乡村', limit=5)
    assert short['result']['total'] >= 1

    # 相关文档走 FTS5
    related = svc.get_related_documents(docs[0]['id'], 3)
    assert related['related_by'] in ('fts5', 'keywords')


def test_empty_db_degrades_gracefully(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT))
    from scripts.service.search import DocumentSearchService
    svc = DocumentSearchService(tmp_path / 'missing.db')
    assert svc.search(keywords='任意')['result']['total'] == 0
    assert svc.get_statistics()['total_documents'] == 0
    assert svc.get_document('x') is None


def test_outline_and_recommend():
    import sys
    sys.path.insert(0, str(ROOT))
    from scripts.service.document_builder import DocumentOutlineBuilder
    from scripts.service.search import StructureRecommendationService

    builder = DocumentOutlineBuilder(ROOT / 'knowledge' / 'patterns')
    outline = builder.build_document_outline('人工智能产业高质量发展', doc_type='讲话')
    assert outline['outline'] and outline['structure_pattern'] == 'speech_v1'

    rec = StructureRecommendationService(ROOT / 'knowledge' / 'patterns')
    assert rec.recommend_structure('关于推进工作的指示')['document_type'] == '指示'


def test_api_endpoints():
    pytest.importorskip('httpx')
    from fastapi.testclient import TestClient
    import sys
    sys.path.insert(0, str(ROOT))
    from api.server import app

    # 用构建好的示例索引，避免测试依赖工作区既有 data/
    from scripts.dataset.build_index import IndexBuilder
    import tempfile, os
    tmp = tempfile.mkdtemp()
    IndexBuilder(Path(tmp)).build_index(sample_docs())
    os.environ['ODDS_TEST_DB'] = str(Path(tmp) / 'indexes' / 'document_index.db')

    with TestClient(app) as client:
        assert client.get('/').status_code == 200
        r = client.post('/api/search', json={'keywords': '人工智能', 'limit': 5})
        assert r.status_code == 200 and r.json()['result']['total'] >= 1
        assert client.get('/api/statistics').status_code == 200
        assert client.post('/api/recommend/structure', json={'title': '关于工作的指示'}).status_code == 200
        assert client.post('/api/generate/outline', json={'topic': '高质量发展'}).status_code == 200


def test_example_data_conforms_to_jsonschema():
    """示例数据必须通过真正的 JSON Schema 校验（enum / pattern / format）。

    此前 CI 只跑内置 DatasetValidator（仅查必填字段与 URL 前缀），
    导致 document_type 缺 '指示'、themes.role 与 TopicExtractor 输出不一致、
    document_subtype 出现 enum 外的 '一般' 等缺陷长期未被发现。
    """
    pytest.importorskip('jsonschema')
    import jsonschema
    schema = json.loads((ROOT / 'schemas' / 'document.schema.json').read_text(encoding='utf-8'))
    # schema 自身必须是合法的 Draft-07
    jsonschema.Draft7Validator.check_schema(schema)

    validator = jsonschema.Draft7Validator(schema)
    for doc in sample_docs():
        errors = sorted(validator.iter_errors(doc), key=lambda e: e.path)
        assert not errors, f"{doc['id']}: {[e.message for e in errors]}"


def test_pipeline_produces_documents_and_conforms():
    """端到端：raw -> build_dataset 必须产出文档，且字段落在 schema enum 内。

    回归 keyword_extractor 的 jieba 缺陷（jieba.cut 产出 str 却被当成
    (word, flag) 解包，导致每篇都异常、最终静默产出 0 篇）。
    """
    pytest.importorskip('jsonschema')
    import jsonschema
    import sys
    sys.path.insert(0, str(ROOT))
    from scripts.dataset.build_dataset import DatasetBuilder

    tmp = Path(tempfile.mkdtemp())
    raw = [
        {"doc_id": "1", "title": "在推进新型工业化会议上的重要讲话",
         "content": "<p>会议强调，要推进人工智能产业发展，加强关键技术攻关。</p>",
         "raw_url": "https://jhsjk.people.cn/article/1",
         "publish_date": "2026-09-18", "category": "最新"},
        {"doc_id": "2", "title": "关于推进乡村振兴工作的指示",
         "content": "<p>坚持农业农村优先发展，保障粮食安全。</p>",
         "raw_url": "https://www.12371.cn/special/xxzd/2",
         "publish_date": "2026-09-19", "category": "最新"},
        # 无法识别域名的来源，验证 source 回退不为空
        {"doc_id": "3", "title": "普通会议报道",
         "content": "<p>正文内容。</p>",
         "raw_url": "https://unknown.example.com/a",
         "publish_date": "2026-09-20", "category": "最新"},
    ]
    raw_file = tmp / 'raw.json'
    raw_file.write_text(json.dumps({"articles": raw}, ensure_ascii=False), encoding='utf-8')

    builder = DatasetBuilder(tmp / 'raw', tmp / 'structured')
    docs, stats = builder.run_full_pipeline(raw_file, 'documents.jsonl')

    # 关键回归点：有输入就必须有产出（此前是静默 0 篇 + "validation passed: 0/0"）
    assert docs, "pipeline produced 0 documents"
    assert stats['total_documents'] == len(docs)
    # 输出路径由 DatasetBuilder 统一收敛到 output_dir，不再写到仓库根目录
    assert (tmp / 'structured' / 'documents.jsonl').exists()

    schema = json.loads((ROOT / 'schemas' / 'document.schema.json').read_text(encoding='utf-8'))
    validator = jsonschema.Draft7Validator(schema)
    for doc in docs:
        errors = sorted(validator.iter_errors(doc), key=lambda e: e.path)
        assert not errors, f"{doc['id']}: {[e.message for e in errors]}"
        assert doc['source'], f"{doc['id']} has empty source"


def test_dataset_pipeline_raises_on_total_failure():
    """全部文档处理失败时必须抛错，而不是静默返回空数据集。"""
    import sys
    sys.path.insert(0, str(ROOT))
    from scripts.dataset.build_dataset import DatasetBuilder

    tmp = Path(tempfile.mkdtemp())
    raw_file = tmp / 'raw.json'
    raw_file.write_text(json.dumps({"articles": []}), encoding='utf-8')
    builder = DatasetBuilder(tmp / 'raw', tmp / 'structured')
    with pytest.raises(ValueError):
        builder.run_full_pipeline(raw_file, 'documents.jsonl')


def test_doc_type_inference_is_shared():
    """recommend 与 outline 必须使用同一套类型推断，避免同一标题得到不同结构。"""
    import sys
    sys.path.insert(0, str(ROOT))
    from scripts.service.search import StructureRecommendationService
    from scripts.service.document_builder import DocumentOutlineBuilder

    recommend = StructureRecommendationService(ROOT / 'knowledge' / 'patterns')
    outline = DocumentOutlineBuilder(ROOT / 'knowledge' / 'patterns')

    for title in ['关于推进人工智能产业发展的指示', '在全体会议上的讲话',
                  '考察科技创新工作', '会见外国使节', '重要文章发表', '没有任何类型线索的标题']:
        a = recommend._infer_doc_type(title)
        b = outline._infer_doc_type(title)
        # 显式给出类型词时两端必须一致；仅无类型词时允许 fallback 不同
        if any(k in title for k in ['指示', '讲话', '考察', '会见', '文章']):
            assert a == b, f"{title}: recommend={a} outline={b}"

    # '指示' 必须能被推断出来（此前 recommend 词表缺 '文章'、且 '指示' 优先级偏低）
    assert recommend._infer_doc_type('关于推进工作的指示') == '指示'
    assert recommend._infer_doc_type('重要文章发表') == '文章'


def test_short_keyword_falls_back_to_content_match(tmp_path):
    """2 字关键词（trigram 无法匹配）必须能通过降级路径命中标题/关键词/正文。"""
    import sys
    sys.path.insert(0, str(ROOT))
    from scripts.dataset.build_index import IndexBuilder
    from scripts.service.search import DocumentSearchService

    docs = [{
        "id": "people_20260918_9001", "title": "某项工作会议材料", "date": "2026-09-18",
        "source": "人民网", "source_url": "https://jhsjk.people.cn/article/9001",
        "category": "最新", "document_type": "讲话",
        "keywords": ["粮食安全"], "content": "要牢牢守住粮食安全底线，推进乡村发展。",
    }]
    IndexBuilder(tmp_path).build_index(docs)
    svc = DocumentSearchService(tmp_path / 'indexes' / 'document_index.db')

    # 正文命中（标题不含"粮食"）
    assert svc.search(keywords='粮食', limit=10)['result']['total'] == 1
    # keywords 字段命中
    assert svc.search(keywords='粮食安全', limit=10)['result']['total'] == 1
    # 1 字关键词也不应崩溃
    assert svc.search(keywords='粮', limit=10)['result']['total'] >= 0


def test_search_by_theme_total_is_match_count(tmp_path):
    """search_by_theme 的 total 必须是匹配总数，而非 limit 截断后的数量。"""
    import sys
    sys.path.insert(0, str(ROOT))
    from scripts.dataset.build_index import IndexBuilder
    from scripts.service.search import DocumentSearchService

    docs = [{
        "id": f"people_20260918_{8000 + i}", "title": f"文档{i}",
        "date": f"2026-09-{10 + i:02d}", "source": "人民网",
        "source_url": f"https://jhsjk.people.cn/article/{8000 + i}",
        "category": "最新", "document_type": "讲话",
        "themes": [{"name": "人工智能", "role": "core_goal"}],
    } for i in range(12)]
    IndexBuilder(tmp_path).build_index(docs)
    svc = DocumentSearchService(tmp_path / 'indexes' / 'document_index.db')

    result = svc.search_by_theme('人工智能', limit=3)
    assert result['result']['total'] == 12
    assert result['result']['count'] == 3
    assert len(result['result']['documents']) == 3


def test_related_documents_missing_db_and_doc(tmp_path):
    """索引库/文档缺失时返回可判别的错误标识，供 API 层映射为 404/503。"""
    import sys
    sys.path.insert(0, str(ROOT))
    from scripts.service.search import DocumentSearchService

    missing_db = DocumentSearchService(tmp_path / 'missing.db')
    assert missing_db.get_related_documents('x')['error'] == 'database_not_found'

    svc = DocumentSearchService(tmp_path / 'not_created.db')
    assert svc.get_related_documents('x')['error'] == 'database_not_found'


def test_api_related_returns_404_for_unknown_doc(tmp_path):
    """GET /api/documents/{id}/related 对不存在的文档应返回 404 而非 200+error。"""
    pytest.importorskip('httpx')
    from fastapi.testclient import TestClient
    import sys
    sys.path.insert(0, str(ROOT))
    from scripts.dataset.build_index import IndexBuilder
    from api.server import app

    tmp = tempfile.mkdtemp()
    IndexBuilder(Path(tmp)).build_index(sample_docs())
    os.environ['ODDS_TEST_DB'] = str(Path(tmp) / 'indexes' / 'document_index.db')

    with TestClient(app) as client:
        assert client.get('/api/documents/does_not_exist/related').status_code == 404


def test_find_latest_raw_file_prefers_new_articles(tmp_path):
    """回归：crawl 产物是 new_articles_<时间戳>.json，不是 all_articles.json。

    full-pipeline 曾硬编码 data/raw/index/all_articles.json（从不生成），
    导致完整流程必然 FileNotFoundError。统一由 find_latest_raw_file 定位。
    """
    import sys
    sys.path.insert(0, str(ROOT))
    from main import find_latest_raw_file

    raw = tmp_path / 'raw'
    index = raw / 'index'
    index.mkdir(parents=True)
    # 旧路径文件存在，但新产物应优先
    (index / 'all_articles.json').write_text('{"articles": []}', encoding='utf-8')
    old = raw / 'new_articles_20260101_000000.json'
    new = raw / 'new_articles_20261207_120000.json'
    old.write_text('{"articles": [{"doc_id": "1"}]}', encoding='utf-8')
    new.write_text('{"articles": [{"doc_id": "2"}]}', encoding='utf-8')

    assert find_latest_raw_file(raw) == new

    # 无新产物时回退旧路径
    old.unlink()
    new.unlink()
    assert find_latest_raw_file(raw) == index / 'all_articles.json'

    # 都没有时明确报错，而不是静默使用错误路径
    (index / 'all_articles.json').unlink()
    with pytest.raises(FileNotFoundError):
        find_latest_raw_file(raw)


def test_summary_v1_pattern_is_recognized():
    """summary_v1 必须能被类型推断、recommend 与 outline 全链路识别。"""
    import sys
    sys.path.insert(0, str(ROOT))
    import json
    import jsonschema
    from scripts.service.doc_types import infer_doc_type
    from scripts.service.search import StructureRecommendationService
    from scripts.service.document_builder import DocumentOutlineBuilder

    patterns_dir = ROOT / 'knowledge' / 'patterns'
    pattern_path = patterns_dir / 'summary_v1.json'
    assert pattern_path.exists(), 'summary_v1.json 缺失'

    # 模式文件符合 pattern.schema.json
    pattern = json.loads(pattern_path.read_text(encoding='utf-8'))
    schema = json.loads((ROOT / 'schemas' / 'pattern.schema.json').read_text(encoding='utf-8'))
    jsonschema.validate(pattern, schema)
    assert pattern['document_type'] == '总结'

    # 类型推断：总结类标题优先命中
    assert infer_doc_type('XX单位2026年12月党建工作总结') == '总结'
    assert infer_doc_type('关于2026年度工作的述职报告') == '总结'

    # document_type enum 必须容纳"总结"
    doc_schema = json.loads((ROOT / 'schemas' / 'document.schema.json').read_text(encoding='utf-8'))
    assert '总结' in doc_schema['properties']['document_type']['enum']

    # recommend 与 outline 两端都能匹配到 summary_v1
    recommend = StructureRecommendationService(patterns_dir)
    r = recommend.recommend_structure('XX单位2026年12月党建工作总结')
    assert r['document_type'] == '总结'
    assert r['recommended_structure']['pattern_id'] == 'summary_v1'

    outline = DocumentOutlineBuilder(patterns_dir)
    o = outline.build_document_outline('XX单位2026年12月党建工作总结')
    assert o['document_type'] == '总结'
    assert o['structure_pattern'] == 'summary_v1'
    section_names = [s['section_name'] for s in o['outline']]
    assert '基本情况' in section_names
    assert '主要工作及成效' in section_names
    assert '存在问题' in section_names
    assert '下一步打算' in section_names
