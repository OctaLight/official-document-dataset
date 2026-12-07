#!/usr/bin/env python3
"""
检索服务
提供结构化检索能力。

v2 修复：
- 关键词检索改走 FTS5（trigram），短词/异常降级 LIKE，不再全表扫描。
- 每次调用使用独立连接并 try/finally 关闭，消除全局单例 conn 的并发竞态与泄漏。
"""

import json
import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any, Optional

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _fts_phrase(keyword: str) -> str:
    """转义为 FTS5 短语查询"""
    return '"' + keyword.replace('"', '""') + '"'


class DocumentSearchService:
    """文档检索服务（无状态，每次调用独立连接，线程/协程安全）"""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _table_exists(self, conn, name: str) -> bool:
        try:
            conn.execute(f"SELECT 1 FROM {name} LIMIT 1")
            return True
        except sqlite3.OperationalError:
            return False

    def _empty_result(self, query: Dict[str, Any]) -> Dict[str, Any]:
        """数据库不存在时的统一空结果，避免 API 抛 500"""
        return {
            'query': query,
            'result': {'total': 0, 'count': 0, 'documents': []},
            'timestamp': datetime.now().isoformat()
        }

    def search(self,
               keywords: str = '',
               category: str = None,
               doc_type: str = None,
               domain: str = None,
               date_start: str = None,
               date_end: str = None,
               limit: int = 20,
               offset: int = 0) -> Dict[str, Any]:
        """结构化检索：多条件组合 + FTS5 全文匹配"""
        if not self.db_path.exists():
            return self._empty_result({
                'keywords': keywords, 'category': category, 'doc_type': doc_type,
                'domain': domain, 'date_start': date_start, 'date_end': date_end,
                'limit': limit, 'offset': offset
            })

        where: List[str] = []
        params: List[Any] = []
        joins = ""

        if keywords:
            if len(keywords) >= 3 and self._fts_available():
                # FTS5 trigram 要求查询至少 3 个字符（SQLite 设计限制，
                # 如 trigram 索引下 "乡村"/"人工" 这类二字词永远 0 命中），
                # 因此仅 3 字及以上走 FTS，短词交给下方 LIKE 降级。
                joins = "JOIN documents_fts f ON f.id = d.id"
                where.append("documents_fts MATCH ?")
                params.append(_fts_phrase(keywords))
            else:
                # 短词（1-2 字）或 FTS 不可用：降级 LIKE。
                # 注：documents 表不存正文（仅 content_length），因此正文命中
                # 依赖 legacy 的 fulltext_index 词条表（由 build_index 按 2-4 字滑窗写入）。
                like = f'%{keywords}%'
                where.append('''(d.title LIKE ? OR d.keywords LIKE ? OR d.id IN (
                    SELECT doc_id FROM fulltext_index WHERE word LIKE ?))''')
                params.extend([like, like, like])

        if category:
            where.append('d.category = ?'); params.append(category)
        if doc_type:
            where.append('d.document_type = ?'); params.append(doc_type)
        if domain:
            where.append('d.domains LIKE ?'); params.append(f'%{domain}%')
        if date_start:
            where.append('d.date >= ?'); params.append(date_start)
        if date_end:
            where.append('d.date <= ?'); params.append(date_end)

        where_clause = ('WHERE ' + ' AND '.join(where)) if where else ''
        limit = max(0, min(int(limit), 100))   # 防止超大 limit 拖垮服务
        offset = max(0, int(offset))

        with self._connect() as conn:
            try:
                rows = conn.execute(f'''
                    SELECT d.* FROM documents d {joins}
                    {where_clause}
                    ORDER BY d.date DESC LIMIT ? OFFSET ?
                ''', params + [limit, offset]).fetchall()
                documents = [dict(r) for r in rows]

                total = conn.execute(f'''
                    SELECT COUNT(*) FROM documents d {joins} {where_clause}
                ''', params).fetchone()[0]
            except sqlite3.OperationalError as e:
                logger.warning(f"Search query failed ({e}); degraded to metadata-only scan")
                rows = conn.execute('''
                    SELECT * FROM documents ORDER BY date DESC LIMIT ? OFFSET ?
                ''', [limit, offset]).fetchall()
                documents = [dict(r) for r in rows]
                total = conn.execute('SELECT COUNT(*) FROM documents').fetchone()[0]

        return {
            'query': {
                'keywords': keywords, 'category': category, 'doc_type': doc_type,
                'domain': domain, 'date_start': date_start, 'date_end': date_end,
                'limit': limit, 'offset': offset
            },
            'result': {'total': total, 'count': len(documents), 'documents': documents},
            'timestamp': datetime.now().isoformat()
        }

    def _fts_available(self) -> bool:
        if not self.db_path.exists():
            return False
        try:
            with self._connect() as conn:
                return self._table_exists(conn, 'documents_fts')
        except sqlite3.Error:
            return False

    def search_by_theme(self, theme: str, limit: int = 20) -> Dict[str, Any]:
        limit = max(0, min(int(limit), 100))
        empty = {'query': {'theme': theme},
                 'result': {'total': 0, 'count': 0, 'documents': []},
                 'timestamp': datetime.now().isoformat()}
        if not self.db_path.exists():
            return empty
        with self._connect() as conn:
            # total 必须是“匹配总数”而非截断后的数量（与 search() 保持一致）
            total = conn.execute('''
                SELECT COUNT(DISTINCT d.id) FROM documents d
                JOIN theme_index ti ON d.id = ti.doc_id
                WHERE ti.theme_name LIKE ?
            ''', (f'%{theme}%',)).fetchone()[0]
            rows = conn.execute('''
                SELECT DISTINCT d.* FROM documents d
                JOIN theme_index ti ON d.id = ti.doc_id
                WHERE ti.theme_name LIKE ? ORDER BY d.date DESC LIMIT ?
            ''', (f'%{theme}%', limit)).fetchall()
            documents = [dict(r) for r in rows]
        return {
            'query': {'theme': theme},
            'result': {'total': total, 'count': len(documents), 'documents': documents},
            'timestamp': datetime.now().isoformat()
        }

    def get_related_documents(self, doc_id: str, limit: int = 10) -> Dict[str, Any]:
        limit = max(0, min(int(limit), 50))
        if not self.db_path.exists():
            # 调用方（API 层）据此返回 404，而不是把错误当正常结果透传成 200
            return {'error': 'database_not_found', 'doc_id': doc_id, 'related_documents': []}
        with self._connect() as conn:
            row = conn.execute('SELECT * FROM documents WHERE id = ?', (doc_id,)).fetchone()
            if not row:
                return {'error': 'document_not_found', 'doc_id': doc_id, 'related_documents': []}
            current = dict(row)

            keywords = json.loads(current.get('keywords', '[]') or '[]')[:5]
            if not keywords:
                return {'current_doc': current, 'related_documents': [], 'related_by': 'none'}

            # 基于关键词的相关文档：FTS5 批量 OR 匹配，降级 legacy 词条表
            try:
                if len(keywords[0]) >= 3 and self._table_exists(conn, 'documents_fts'):
                    expr = ' OR '.join([_fts_phrase(k) for k in keywords])
                    rows = conn.execute('''
                        SELECT d.*, 1 AS match_count FROM documents d
                        JOIN documents_fts f ON f.id = d.id
                        WHERE documents_fts MATCH ? AND d.id != ?
                        ORDER BY d.date DESC LIMIT ?
                    ''', (expr, doc_id, limit)).fetchall()
                    related_by = 'fts5'
                else:
                    placeholders = ','.join(['?' for _ in keywords])
                    rows = conn.execute(f'''
                        SELECT d.*, COUNT(*) AS match_count FROM documents d
                        JOIN fulltext_index fti ON d.id = fti.doc_id
                        WHERE fti.word IN ({placeholders}) AND d.id != ?
                        GROUP BY d.id ORDER BY match_count DESC, d.date DESC LIMIT ?
                    ''', keywords + [doc_id, limit]).fetchall()
                    related_by = 'keywords'
            except sqlite3.OperationalError as e:
                logger.warning(f"Related-doc query failed: {e}")
                rows = []
                related_by = 'none'

        return {
            'current_doc': current,
            'related_documents': [dict(r) for r in rows],
            'related_by': related_by
        }

    def get_document(self, doc_id: str) -> Optional[Dict]:
        if not self.db_path.exists():
            return None
        with self._connect() as conn:
            row = conn.execute('SELECT * FROM documents WHERE id = ?', (doc_id,)).fetchone()
            return dict(row) if row else None

    def get_statistics(self) -> Dict:
        empty = {'total_documents': 0, 'by_category': {}, 'by_type': {}, 'by_date': {}}
        if not self.db_path.exists():
            return empty
        with self._connect() as conn:
            stats = {
                'total_documents': conn.execute('SELECT COUNT(*) FROM documents').fetchone()[0],
                'by_category': {}, 'by_type': {}, 'by_date': {}
            }
            for key, col in [('by_category', 'category'), ('by_type', 'document_type')]:
                stats[key] = {r[0]: r[1] for r in conn.execute(
                    f'SELECT {col}, COUNT(*) FROM documents GROUP BY {col}').fetchall()}
            stats['by_date'] = {r[0]: r[1] for r in conn.execute(
                'SELECT SUBSTR(date,1,7), COUNT(*) FROM documents GROUP BY 1 ORDER BY 1 DESC').fetchall()}
        return stats


class StructureRecommendationService:
    """结构推荐服务"""

    def __init__(self, patterns_dir: Path):
        self.patterns_dir = patterns_dir
        self.patterns = self._load_patterns()

    def _load_patterns(self) -> Dict:
        """加载结构模式 - 从目录读取所有JSON文件"""
        patterns = {}
        if not self.patterns_dir.exists():
            logger.warning(f"Patterns directory not found: {self.patterns_dir}")
            return patterns
        for json_file in sorted(self.patterns_dir.glob('*.json')):
            pattern_id = json_file.stem
            try:
                with open(json_file, 'r', encoding='utf-8') as f:
                    patterns[pattern_id] = json.load(f)
            except Exception as e:
                logger.error(f"Error loading pattern {pattern_id}: {e}")
        return patterns

    def recommend_structure(self, title: str, doc_type: str = None) -> Dict[str, Any]:
        candidate_patterns = []
        for pattern_id, pattern in self.patterns.items():
            if doc_type and pattern.get('document_type') == doc_type:
                candidate_patterns.append({
                    'pattern_id': pattern_id,
                    'pattern_name': pattern.get('pattern_name', ''),
                    'structure': pattern.get('structure', []),
                    'common_sequence': pattern.get('common_sequence', []),
                    'confidence': 0.9
                })
            elif not doc_type:
                inferred_type = self._infer_doc_type(title)
                if pattern.get('document_type') == inferred_type:
                    candidate_patterns.append({
                        'pattern_id': pattern_id,
                        'pattern_name': pattern.get('pattern_name', ''),
                        'structure': pattern.get('structure', []),
                        'common_sequence': pattern.get('common_sequence', []),
                        'confidence': 0.7
                    })

        if not candidate_patterns:
            candidate_patterns.append({
                'pattern_id': 'generic_v1',
                'pattern_name': '通用文档结构',
                'structure': [
                    {'section_name': '开头', 'section_type': 'opening', 'order': 1, 'required': True},
                    {'section_name': '主体', 'section_type': 'main_body', 'order': 2, 'required': True},
                    {'section_name': '结尾', 'section_type': 'closing', 'order': 3, 'required': False}
                ],
                'common_sequence': ['opening', 'main_body', 'closing'],
                'confidence': 0.5
            })

        return {
            'title': title,
            'document_type': doc_type or self._infer_doc_type(title),
            'candidate_patterns': candidate_patterns[:3],
            'recommended_structure': candidate_patterns[0],
            'timestamp': datetime.now().isoformat()
        }

    def _infer_doc_type(self, title: str) -> str:
        """推断文档类型（统一使用 scripts.service.doc_types，与 outline 保持一致）"""
        from scripts.service.doc_types import infer_doc_type
        return infer_doc_type(title)

    def get_patterns(self) -> Dict:
        return {
            'patterns': self.patterns,
            'count': len(self.patterns),
            'timestamp': datetime.now().isoformat()
        }


def main():
    import argparse
    parser = argparse.ArgumentParser(description='检索服务')
    parser.add_argument('--db-path', default='data/indexes/document_index.db')
    parser.add_argument('--patterns-dir', default='knowledge/patterns')
    args = parser.parse_args()

    search_service = DocumentSearchService(Path(args.db_path))
    if search_service.db_path.exists():
        result = search_service.search(keywords='人工智能', limit=5)
        print(f"Search results: {result['result']['total']} documents found")
    else:
        print(f"Database not found: {args.db_path} (run 'python main.py init-example' first)")

    recommend_service = StructureRecommendationService(Path(args.patterns_dir))
    rec_result = recommend_service.recommend_structure('关于推进人工智能产业发展的重要文件', '指示')
    print("\nRecommended structure:")
    print(json.dumps(rec_result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
