#!/usr/bin/env python3
"""
索引构建器
为数据集构建检索索引。

检索方案（v2）：
- 主方案：SQLite FTS5 + trigram 分词，支持中文任意子串匹配（需 SQLite >= 3.34）。
- 兼容回退：旧版 SQLite 无 trigram 时使用通用 FTS5；再退一步可用 LIKE 扫描。
- 保留 legacy 的 fulltext_index / theme_index 表以兼容旧调用方。
"""

import json
import logging
import re
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any
import sqlite3

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def escape_fts_query(keyword: str) -> str:
    """把用户输入转成 FTS5 短语查询，避免语法错误/注入。"""
    return '"' + keyword.replace('"', '""') + '"'


# 用于分词的句子分隔符（中英文标点）
_SENTENCE_SPLIT_RE = re.compile(r'[\s，。、；：！？“”‘’（）《》〈〉【】…\-—_,.;:!?()\[\]{}"\']+')


def _segment_with_jieba(text: str) -> List[str]:
    """用 jieba 分词（与 KeywordExtractor 保持一致的词粒度）"""
    try:
        import jieba
    except ImportError:
        return []
    tokens = []
    for token in jieba.cut(text, cut_all=False):
        token = token.strip()
        # 仅保留长度 >= 2 的中文词（英文/数字词对中文检索无意义，且 trigram 不覆盖）
        if len(token) >= 2 and re.fullmatch(r'[\u4e00-\u9fff]{2,8}', token):
            tokens.append(token)
    return tokens


def _segment_fallback(text: str) -> List[str]:
    """jieba 不可用时的降级分词：先按标点切句，再取句内 2/3 字连续子串。

    与旧版的全文滑窗不同，这里不会跳句/跳词拼接，避免造出“工智能产”这类假词。
    """
    tokens = []
    for segment in _SENTENCE_SPLIT_RE.split(text):
        if not segment:
            continue
        # 保留完整片段（如“粮食安全底线”本身）
        if re.fullmatch(r'[\u4e00-\u9fff]{2,8}', segment):
            tokens.append(segment)
        # 再补充滑动的 2 字与 3 字窗口（仅限同一句子内部）
        for size in (2, 3):
            for start in range(0, max(0, len(segment) - size + 1)):
                window = segment[start:start + size]
                if re.fullmatch(r'[\u4e00-\u9fff]{%d}' % size, window):
                    tokens.append(window)
    return tokens


def _segment_for_index(text: str) -> List[str]:
    """为 fulltext_index 生成分词结果（保序去重）"""
    if not text:
        return []
    tokens = _segment_with_jieba(text) or _segment_fallback(text)
    seen = set()
    result = []
    for token in tokens:
        if token not in seen:
            seen.add(token)
            result.append(token)
    return result


def create_schema(conn: sqlite3.Connection) -> None:
    """创建数据库表结构（可独立初始化或随构建执行）"""
    cursor = conn.cursor()

    # 文档表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS documents (
            id TEXT PRIMARY KEY,
            title TEXT,
            date TEXT,
            source TEXT,
            source_url TEXT,
            category TEXT,
            document_type TEXT,
            document_subtype TEXT,
            domains TEXT,
            subjects TEXT,
            keywords TEXT,
            content_hash TEXT,
            content_length INTEGER,
            created_at TEXT
        )
    ''')

    # FTS5 全文索引：trigram 对中文子串检索友好
    try:
        cursor.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts "
            "USING fts5(id UNINDEXED, title, content, tokenize='trigram')"
        )
    except sqlite3.OperationalError:
        # 旧版 SQLite 不支持 trigram，退回默认 unicode61
        cursor.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts "
            "USING fts5(id UNINDEXED, title, content)"
        )

    # legacy 全文索引表（保留兼容）
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS fulltext_index (
            doc_id TEXT,
            word TEXT,
            position INTEGER,
            PRIMARY KEY (doc_id, word, position)
        )
    ''')

    # 主题索引表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS theme_index (
            doc_id TEXT,
            theme_name TEXT,
            theme_role TEXT,
            confidence REAL,
            PRIMARY KEY (doc_id, theme_name)
        )
    ''')

    conn.commit()


class IndexBuilder:
    """索引构建器"""

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.db_path = data_dir / 'indexes' / 'document_index.db'
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def build_index(self, documents: List[Dict]):
        """从完整数据集重建索引（会先清空旧索引，避免残留）"""
        logger.info(f"Building index for {len(documents)} documents")

        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        create_schema(conn)

        # 全量重建：清空旧数据，保证索引与数据集一致
        cursor.execute('DELETE FROM documents')
        cursor.execute('DELETE FROM documents_fts')
        cursor.execute('DELETE FROM fulltext_index')
        cursor.execute('DELETE FROM theme_index')

        for doc in documents:
            self._insert_document(cursor, doc)
            self._insert_fts(cursor, doc)
            self._build_fulltext_index(cursor, doc)   # legacy 兼容
            self._build_theme_index(cursor, doc)

        cursor.execute('CREATE INDEX IF NOT EXISTS idx_date ON documents(date)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_category ON documents(category)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_type ON documents(document_type)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_domain ON documents(domains)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_keyword ON documents(keywords)')

        conn.commit()
        conn.close()
        logger.info(f"Index built successfully at {self.db_path}")

    def _insert_document(self, cursor, doc: Dict):
        """插入文档元数据"""
        cursor.execute('''
            INSERT OR REPLACE INTO documents
            (id, title, date, source, source_url, category, document_type, document_subtype,
             domains, subjects, keywords, content_hash, content_length, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            doc.get('id'),
            doc.get('title'),
            doc.get('date'),
            doc.get('source'),
            doc.get('source_url'),
            doc.get('category'),
            doc.get('document_type'),
            doc.get('document_subtype'),
            json.dumps(doc.get('domains', []), ensure_ascii=False),
            json.dumps(doc.get('subjects', []), ensure_ascii=False),
            json.dumps(doc.get('keywords', []), ensure_ascii=False),
            doc.get('content_hash'),
            len(doc.get('content', '')),
            doc.get('metadata', {}).get('processed_at', datetime.now().isoformat())
        ))

    def _insert_fts(self, cursor, doc: Dict):
        """写入 FTS5 全文索引"""
        try:
            cursor.execute(
                'INSERT INTO documents_fts(id, title, content) VALUES (?, ?, ?)',
                (doc.get('id'), doc.get('title', ''), doc.get('content', ''))
            )
        except sqlite3.OperationalError as e:
            logger.warning(f"FTS5 insert skipped for {doc.get('id')}: {e}")

    def _build_fulltext_index(self, cursor, doc: Dict):
        """构建 legacy 词条表（短词降级检索依赖它）

        修复说明：
        - 原实现用 `re.findall(r'[\u4e00-\u9fff]{2,4}', content)` 做“滑窗”切词，
          产出的是 "工智能产"、"发展加强" 这类跳词垃圾词条，并且会把不存在的词
          （如“粮食安全”）写入无关文档，造成误命中。
        - 现改为：优先用 jieba 真实分词（与关键词提取器一致），jieba 不可用时
          回退到按标点切句 + 2/3 字组合；同时去重，避免重复写入肨胀索引。
        """
        doc_id = doc.get('id')
        words = _segment_for_index(doc.get('content', ''))
        for i, word in enumerate(words[:2000]):  # 限制单篇词条数，避免索引膨胀
            cursor.execute('''
                INSERT OR REPLACE INTO fulltext_index (doc_id, word, position)
                VALUES (?, ?, ?)
            ''', (doc_id, word, i))

    def _build_theme_index(self, cursor, doc: Dict):
        """构建主题索引"""
        doc_id = doc.get('id')
        for theme in doc.get('themes', []):
            cursor.execute('''
                INSERT OR REPLACE INTO theme_index (doc_id, theme_name, theme_role, confidence)
                VALUES (?, ?, ?, ?)
            ''', (
                doc_id,
                theme.get('name'),
                theme.get('role'),
                theme.get('confidence', 0.5)
            ))

    def search_by_keyword(self, keyword: str, limit: int = 20) -> List[Dict]:
        """按关键词搜索（FTS5 优先，短语过短时降级 LIKE）"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        try:
            if len(keyword) >= 3:
                cursor.execute('''
                    SELECT d.* FROM documents d
                    JOIN documents_fts f ON f.id = d.id
                    WHERE documents_fts MATCH ?
                    ORDER BY d.date DESC LIMIT ?
                ''', (escape_fts_query(keyword), limit))
            else:
                cursor.execute('''
                    SELECT * FROM documents
                    WHERE title LIKE ? OR id IN (
                        SELECT doc_id FROM fulltext_index WHERE word LIKE ?
                    )
                    ORDER BY date DESC LIMIT ?
                ''', (f'%{keyword}%', f'%{keyword}%', limit))
            return [dict(row) for row in cursor.fetchall()]
        except sqlite3.OperationalError as e:
            logger.warning(f"FTS query failed, fallback to LIKE: {e}")
            cursor.execute('''
                SELECT * FROM documents WHERE title LIKE ? ORDER BY date DESC LIMIT ?
            ''', (f'%{keyword}%', limit))
            return [dict(row) for row in cursor.fetchall()]
        finally:
            conn.close()

    def search_by_category(self, category: str, limit: int = 20) -> List[Dict]:
        return self._fetch('SELECT * FROM documents WHERE category = ? ORDER BY date DESC LIMIT ?',
                           (category, limit))

    def search_by_date_range(self, start_date: str, end_date: str, limit: int = 100) -> List[Dict]:
        return self._fetch('SELECT * FROM documents WHERE date >= ? AND date <= ? ORDER BY date DESC LIMIT ?',
                           (start_date, end_date, limit))

    def search_by_theme(self, theme: str, limit: int = 20) -> List[Dict]:
        return self._fetch('''
            SELECT DISTINCT d.* FROM documents d
            JOIN theme_index ti ON d.id = ti.doc_id
            WHERE ti.theme_name LIKE ? ORDER BY d.date DESC LIMIT ?
        ''', (f'%{theme}%', limit))

    def get_document_by_id(self, doc_id: str) -> Dict:
        rows = self._fetch('SELECT * FROM documents WHERE id = ?', (doc_id,))
        return rows[0] if rows else None

    def get_statistics(self) -> Dict:
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        stats = {}
        try:
            cursor.execute('SELECT COUNT(*) FROM documents')
            stats['total_documents'] = cursor.fetchone()[0]
            cursor.execute('SELECT category, COUNT(*) FROM documents GROUP BY category')
            stats['by_category'] = {r[0]: r[1] for r in cursor.fetchall()}
            cursor.execute('SELECT document_type, COUNT(*) FROM documents GROUP BY document_type')
            stats['by_type'] = {r[0]: r[1] for r in cursor.fetchall()}
            cursor.execute('SELECT SUBSTR(date,1,7), COUNT(*) FROM documents GROUP BY 1 ORDER BY 1 DESC')
            stats['by_date'] = {r[0]: r[1] for r in cursor.fetchall()}
        finally:
            conn.close()
        return stats

    def _fetch(self, sql: str, params: tuple) -> List[Dict]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            return [dict(row) for row in conn.execute(sql, params).fetchall()]
        finally:
            conn.close()


def main():
    import argparse
    parser = argparse.ArgumentParser(description='构建索引')
    parser.add_argument('--input', '-i', required=True, help='数据集文件')
    args = parser.parse_args()

    builder = IndexBuilder(Path('data'))
    with open(args.input, 'r', encoding='utf-8') as f:
        documents = [json.loads(line) for line in f if line.strip()]

    builder.build_index(documents)
    stats = builder.get_statistics()
    print(f"\nIndex Statistics:")
    print(f"  Total documents: {stats['total_documents']}")
    print(f"  By category: {stats['by_category']}")
    print(f"  By type: {stats['by_type']}")


if __name__ == '__main__':
    main()
