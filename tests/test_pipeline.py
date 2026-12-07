"""冒烟测试：验证示例数据、FTS5 检索、降级、API 端点与结构生成。"""
import json
import sqlite3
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
