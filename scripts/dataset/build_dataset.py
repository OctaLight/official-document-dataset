#!/usr/bin/env python3
"""
数据集构建器
整合所有处理步骤，构建最终数据集
"""

import json
import hashlib
import logging
import sys
import os
import traceback
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any

# 添加项目根目录到Python路径
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from scripts.parser.clean_html import clean_html
from scripts.parser.normalize_text import normalize_text
from scripts.parser.extract_metadata import MetadataExtractor
from scripts.analyzer.structure_analyzer import StructureAnalyzer
from scripts.analyzer.topic_extractor import TopicExtractor
from scripts.analyzer.keyword_extractor import KeywordExtractor

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class DatasetBuilder:
    """数据集构建器"""
    
    # source 为 Schema 必填字段。当详情页未标注具体媒体时，
    # 按原文链接域名回退到站点级来源，避免数据集因空 source 而校验失败。
    SOURCE_BY_DOMAIN = (
        ('jhsjk.people.cn', '人民网'),
        ('people.cn', '人民网'),
        ('12371.cn', '12371.cn'),
        ('qstheory.cn', 'qstheory.cn'),
        ('xinhuanet.com', '新华社'),
        ('gov.cn', '中国政府网'),
    )
    DEFAULT_SOURCE = '未知来源'

    def __init__(self, raw_data_dir: Path, output_dir: Path):
        self.raw_data_dir = raw_data_dir
        self.output_dir = output_dir
        self.metadata_extractor = MetadataExtractor()
        self.structure_analyzer = StructureAnalyzer()
        self.topic_extractor = TopicExtractor()
        self.keyword_extractor = KeywordExtractor()
        
        # 创建输出目录
        self.output_dir.mkdir(parents=True, exist_ok=True)
    
    def build_dataset(self, raw_documents: List[Dict]) -> List[Dict]:
        """构建数据集"""
        logger.info(f"Building dataset from {len(raw_documents)} raw documents")
        
        processed_documents = []
        failures: List[Dict[str, Any]] = []
        
        for i, raw_doc in enumerate(raw_documents):
            logger.info(f"Processing [{i+1}/{len(raw_documents)}]: {raw_doc.get('title', 'Unknown')[:40]}...")
            
            try:
                # 1. 清洗HTML
                cleaned_content = clean_html(raw_doc.get('content', ''))
                
                # 2. 标准化文本
                normalized_content = normalize_text(cleaned_content)
                
                # 3. 提取元数据
                metadata = self.metadata_extractor.extract(
                    title=raw_doc.get('title', ''),
                    content=normalized_content,
                    source_url=raw_doc.get('raw_url', '')
                )
                
                # 4. 分析结构
                structure_analysis = self.structure_analyzer.analyze(
                    content=normalized_content,
                    title=raw_doc.get('title', '')
                )
                
                # 5. 提取主题
                themes = self.topic_extractor.extract_themes(
                    content=normalized_content,
                    title=raw_doc.get('title', '')
                )
                
                # 6. 提取关键词
                keywords = self.keyword_extractor.extract(normalized_content, top_k=15)
                
                # 6.5 解析来源（Schema 必填）：原始值 -> 域名回退 -> 默认值
                source_url = raw_doc.get('raw_url', '') or raw_doc.get('url', '')
                source = (raw_doc.get('source') or '').strip() or self._resolve_source(source_url)
                
                # 7. 组装完整文档
                processed_doc = {
                    'id': self._generate_id(raw_doc),
                    'title': raw_doc.get('title', ''),
                    'date': raw_doc.get('publish_date', ''),
                    'source': source,
                    'source_url': source_url,
                    'category': raw_doc.get('category', ''),
                    'document_type': metadata.get('doc_type', ''),
                    'document_subtype': metadata.get('doc_subtype', ''),
                    'domains': metadata.get('domains', []),
                    'event': metadata.get('event', ''),
                    'location': metadata.get('location', ''),
                    'subjects': metadata.get('subjects', []),
                    'keywords': [k['keyword'] for k in keywords],
                    'themes': themes,
                    'structure': structure_analysis,
                    'policy_points': metadata.get('policy_points', []),
                    'content': normalized_content,
                    'content_hash': hashlib.sha256(normalized_content.encode('utf-8')).hexdigest(),
                    'schema_version': '1.0',
                    'metadata': {
                        'crawl_at': raw_doc.get('extracted_at', datetime.now().isoformat()),
                        'processed_at': datetime.now().isoformat(),
                        'version': 1,
                        'status': 'processed'
                    }
                }
                
                processed_documents.append(processed_doc)
                
            except Exception as e:
                # 记录失败详情（含完整 traceback）而不再静默吞掉，供上层判断是否为系统性故障
                failures.append({
                    'doc_id': raw_doc.get('doc_id', f'index_{i}'),
                    'title': raw_doc.get('title', ''),
                    'error': f"{type(e).__name__}: {e}",
                    'traceback': traceback.format_exc()
                })
                logger.error(f"Error processing document {raw_doc.get('doc_id', 'Unknown')}: {e}",
                             exc_info=True)
                continue
        
        # 失败统计：区分“少量脏数据”与“系统性故障”
        self.last_failures = failures
        if failures:
            logger.warning(f"Failed to process {len(failures)}/{len(raw_documents)} documents "
                           f"(first error: {failures[0]['error']})")
        if raw_documents and not processed_documents:
            logger.error("All documents failed to process - this usually indicates a "
                         "systemic bug rather than bad input data")
        
        logger.info(f"Successfully processed {len(processed_documents)} documents")
        return processed_documents
    
    def _resolve_source(self, source_url: str) -> str:
        """根据原文链接域名推断来源；无法识别时返回默认值（非空，满足 Schema 必填）"""
        if source_url:
            lowered = source_url.lower()
            for domain, source in self.SOURCE_BY_DOMAIN:
                if domain in lowered:
                    return source
        return self.DEFAULT_SOURCE

    def _generate_id(self, doc: Dict) -> str:
        """生成文档ID，满足 Schema pattern: ^people_\\d{8}_\\d+$。

        修复说明（v2）：
        - ID 用定长 16 位十六进制转十进制的截短值，避免超长数字串。
        - 日期缺失时优先用采集日 (extracted_at)，而非内容哈希伪造的随机日期，
          以免把无发布日期的文档错误归入某个月份、污染 by_date 统计。
        """
        digest = hashlib.md5(json.dumps(doc, ensure_ascii=False, sort_keys=True).encode()).hexdigest()

        # 日期段：发布日 -> 采集日 -> 处理当天（真实日期，非随机哈希）
        date = doc.get('publish_date', '') or doc.get('extracted_at', '')
        date_str = ''.join(c for c in str(date)[:10] if c.isdigit())
        if len(date_str) != 8:
            date_str = datetime.now().strftime('%Y%m%d')

        # 数字段：原始 doc_id 为纯数字则沿用，否则用哈希确定性生成定长 ID
        raw_id = str(doc.get('doc_id', ''))
        if raw_id.isdigit():
            numeric_id = raw_id
        else:
            numeric_id = str(int(digest[:16], 16) % 10**12)

        return f"people_{date_str}_{numeric_id}"
    
    def save_dataset(self, documents: List[Dict], filename: str = 'documents.jsonl'):
        """保存数据集为JSONL格式"""
        output_path = self.output_dir / filename
        with open(output_path, 'w', encoding='utf-8') as f:
            for doc in documents:
                f.write(json.dumps(doc, ensure_ascii=False) + '\n')
        logger.info(f"Saved {len(documents)} documents to {output_path}")
        return output_path
    
    def build_statistics(self, documents: List[Dict]) -> Dict:
        """构建统计信息"""
        stats = {
            'total_documents': len(documents),
            'by_category': {},
            'by_type': {},
            'by_domain': {},
            'by_year': {},
            'avg_content_length': 0,
            'avg_keywords_count': 0,
            'avg_themes_count': 0,
        }
        
        if not documents:
            return stats
        
        # 分类统计
        category_counts = {}
        type_counts = {}
        domain_counts = {}
        date_counts = {}
        total_content_length = 0
        total_keywords = 0
        total_themes = 0
        
        for doc in documents:
            # 分类
            cat = doc.get('category', 'unknown')
            category_counts[cat] = category_counts.get(cat, 0) + 1
            
            # 类型
            doc_type = doc.get('document_type', 'unknown')
            type_counts[doc_type] = type_counts.get(doc_type, 0) + 1
            
            # 领域
            for domain in doc.get('domains', []):
                domain_counts[domain] = domain_counts.get(domain, 0) + 1
            
            # 日期
            date = doc.get('date', 'unknown')[:7]  # 年月
            date_counts[date] = date_counts.get(date, 0) + 1
            
            # 长度统计
            total_content_length += len(doc.get('content', ''))
            total_keywords += len(doc.get('keywords', []))
            total_themes += len(doc.get('themes', []))
        
        stats['by_category'] = category_counts
        stats['by_type'] = type_counts
        stats['by_domain'] = domain_counts
        stats['by_year'] = date_counts
        stats['avg_content_length'] = total_content_length // len(documents)
        stats['avg_keywords_count'] = total_keywords // len(documents)
        stats['avg_themes_count'] = total_themes // len(documents)
        
        return stats
    
    def run_full_pipeline(self, raw_file: Path, output_file: str = 'documents.jsonl'):
        """运行完整处理流程"""
        # 加载原始数据
        logger.info(f"Loading raw data from {raw_file}")
        
        # 支持JSON和JSONL格式
        if raw_file.suffix == '.jsonl':
            with open(raw_file, 'r', encoding='utf-8') as f:
                raw_documents = [json.loads(line) for line in f]
        else:
            with open(raw_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                raw_documents = data.get('articles', data.get('documents', []))
        
        logger.info(f"Loaded {len(raw_documents)} raw documents")
        if not raw_documents:
            raise ValueError(f"No raw documents found in {raw_file} (expected 'articles' or 'documents' key)")

        # 构建数据集
        processed_documents = self.build_dataset(raw_documents)

        # 关键：有输入但一篇也没处理成功，判定为系统性故障而非脏数据，直接报错退出
        if not processed_documents:
            first = (getattr(self, 'last_failures', None) or [{}])[0]
            raise RuntimeError(
                f"Processing produced 0 documents from {len(raw_documents)} inputs. "
                f"First failure: {first.get('error', 'unknown')}"
            )

        # schema/一致性校验接入主流程（验证器始终可用，无第三方依赖）
        try:
            from scripts.dataset.validate_dataset import DatasetValidator
            validation = DatasetValidator().validate(processed_documents)
            if validation['invalid']:
                logger.warning(f"Dataset validation: {validation['invalid']} invalid of "
                               f"{validation['total']} (see validation report)")
            else:
                logger.info(f"Dataset validation passed: {validation['valid']}/{validation['total']} valid")
        except Exception as e:
            logger.warning(f"Dataset validation skipped: {e}")

        # 保存数据集到指定路径（以 output_dir 为根，--output 仅作为文件名）
        output_path = self.output_dir / Path(output_file).name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        self.save_dataset(processed_documents, output_path.name)
        
        # 生成统计信息
        stats = self.build_statistics(processed_documents)
        stats['generated_at'] = datetime.now().isoformat()
        
        stats_path = self.output_dir / 'statistics.json'
        with open(stats_path, 'w', encoding='utf-8') as f:
            json.dump(stats, f, ensure_ascii=False, indent=2)
        
        logger.info(f"Dataset building completed!")
        logger.info(f"  - Processed documents: {len(processed_documents)}")
        logger.info(f"  - Output file: {output_path}")
        logger.info(f"  - Statistics: {stats_path}")
        
        return processed_documents, stats


def main():
    import argparse
    
    parser = argparse.ArgumentParser(description='构建数据集')
    parser.add_argument('--input', '-i', required=True, help='原始数据文件')
    parser.add_argument('--output', '-o', default='data/structured/documents.jsonl', help='输出文件名')
    parser.add_argument('--data-dir', default='data')
    
    args = parser.parse_args()
    
    raw_data_dir = Path(args.data_dir) / 'raw'
    output_dir = Path(args.data_dir) / 'structured'
    
    builder = DatasetBuilder(raw_data_dir, output_dir)
    builder.run_full_pipeline(Path(args.input), args.output)


if __name__ == '__main__':
    main()
