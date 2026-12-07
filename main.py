#!/usr/bin/env python3
"""
主程序入口
一键执行完整数据流程
"""

import argparse
import json
import logging
from pathlib import Path
from datetime import datetime

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def find_latest_raw_file(data_dir: Path = Path('data/raw')) -> Path:
    """定位最新的抓取产物，作为 process / full-pipeline 的统一输入来源。

    UpdateCrawler.update() 实际写入 data/raw/new_articles_<时间戳>.json；
    旧版脚本与全量抓取可能写 data/raw/index/all_articles.json。
    优先取最新的 new_articles_*.json，缺失时回退到旧路径以保持兼容。
    """
    data_dir = Path(data_dir)
    candidates = sorted(
        data_dir.glob('new_articles_*.json'),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if candidates:
        return candidates[0]

    for legacy in (
        data_dir / 'index' / 'all_articles.json',
        data_dir / 'all_articles.json',
    ):
        if legacy.exists():
            return legacy

    raise FileNotFoundError(
        f"未找到抓取产物：{data_dir / 'new_articles_*.json'}。"
        f"请先运行 python main.py crawl --days N，或执行 full-pipeline。"
    )


def main():
    parser = argparse.ArgumentParser(
        description='Official Document Intelligence Dataset - 官方文献结构化分析系统',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 抓取近30天数据（产物写入 data/raw/new_articles_<时间戳>.json）
  python main.py crawl --days 30

  # 处理数据（省略 --input 时自动定位最新的抓取产物）
  python main.py process

  # 构建索引
  python main.py index --input data/structured/documents.jsonl

  # 启动服务
  python main.py serve --port 8000

  # 执行完整流程（抓取 → 处理 → 索引，一步到位）
  python main.py full-pipeline --days 365
        """
    )
    
    subparsers = parser.add_subparsers(dest='command', help='可用命令')
    
    # crawl 命令
    crawl_parser = subparsers.add_parser('crawl', help='抓取数据')
    crawl_parser.add_argument('--days', '-d', type=int, default=30, help='抓取近N天的数据')
    crawl_parser.add_argument('--categories', '-c', nargs='+', 
                              default=['latest', 'domestic', 'international'],
                              help='要抓取的分类')
    crawl_parser.add_argument('--output', '-o', default='data/raw/index/all_articles.json',
                              help='兼容旧脚本的参数；实际产物固定为 data/raw/new_articles_<时间戳>.json')
    
    # process 命令
    process_parser = subparsers.add_parser('process', help='处理数据')
    process_parser.add_argument('--input', '-i', default=None,
                                help='输入文件；省略时自动定位 data/raw/new_articles_<时间戳>.json 中最新的一个')
    process_parser.add_argument('--output', '-o', default='data/structured/documents.jsonl',
                                help='输出文件')
    
    # index 命令
    index_parser = subparsers.add_parser('index', help='构建索引')
    index_parser.add_argument('--input', '-i', required=True, help='数据集文件')
    
    # serve 命令
    serve_parser = subparsers.add_parser('serve', help='启动API服务')
    serve_parser.add_argument('--host', default='0.0.0.0', help='主机地址')
    serve_parser.add_argument('--port', '-p', type=int, default=8000, help='端口号')
    
    # search 命令
    search_parser = subparsers.add_parser('search', help='搜索文档')
    search_parser.add_argument('--keywords', '-k', help='搜索关键词')
    search_parser.add_argument('--category', '-c', help='分类')
    search_parser.add_argument('--limit', '-l', type=int, default=10, help='结果数量')
    
    # recommend 命令
    recommend_parser = subparsers.add_parser('recommend', help='推荐结构')
    recommend_parser.add_argument('--title', '-t', required=True, help='文档标题')
    recommend_parser.add_argument('--doc-type', help='文档类型')
    
    # outline 命令
    outline_parser = subparsers.add_parser('outline', help='生成文档大纲')
    outline_parser.add_argument('--topic', '-t', required=True, help='文档主题')
    outline_parser.add_argument('--doc-type', help='文档类型')
    outline_parser.add_argument('--requirement', '-r', help='需求描述')
    outline_parser.add_argument('--output', '-o', help='输出文件')
    
    # full-pipeline 命令
    pipeline_parser = subparsers.add_parser('full-pipeline', help='执行完整流程')
    pipeline_parser.add_argument('--days', '-d', type=int, default=365, help='抓取近N天的数据')

    # init-example 命令：用合成示例快速构建可演示索引（无需联网）
    subparsers.add_parser('init-example', help='载入内置合成示例并构建索引（新克隆后快速验证）')

    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return
    
    # 执行命令
    if args.command == 'init-example':
        logger.info("载入内置合成示例数据（非真实文献，仅供演示）...")
        example_file = Path(__file__).resolve().parent / 'examples' / 'sample_documents.jsonl'
        if not example_file.exists():
            logger.error(f"示例文件不存在: {example_file}")
            return
        with open(example_file, 'r', encoding='utf-8') as f:
            documents = [json.loads(line) for line in f if line.strip()]

        # 写入结构化数据目录并构建索引
        structured_dir = Path('data/structured')
        structured_dir.mkdir(parents=True, exist_ok=True)
        dataset_path = structured_dir / 'sample_documents.jsonl'
        with open(dataset_path, 'w', encoding='utf-8') as f:
            for doc in documents:
                f.write(json.dumps(doc, ensure_ascii=False) + '\n')

        from scripts.dataset.build_index import IndexBuilder
        builder = IndexBuilder(Path('data'))
        builder.build_index(documents)
        stats = builder.get_statistics()
        logger.info(f"示例索引构建完成，共 {stats['total_documents']} 篇（合成示例）")
        logger.info("现在可以运行: python main.py search --keywords 人工智能")
        return

    if args.command == 'crawl':
        logger.info("开始数据抓取...")
        from scripts.crawler.update_recent import UpdateCrawler
        from scripts.crawler.base_crawler import CrawlerConfig

        config = CrawlerConfig()
        crawler = UpdateCrawler(config, Path('data/raw'))
        new_articles = crawler.update(args.days)
        # --output 为兼容旧脚本保留；实际落盘位置由 UpdateCrawler 决定，
        # 统一为 data/raw/new_articles_<时间戳>.json。
        if Path(args.output).name != 'all_articles.json':
            logger.warning(
                "--output 仅作兼容保留，抓取结果实际写入 "
                "data/raw/new_articles_<时间戳>.json；后续处理请用 "
                "python main.py process --input <该文件或省略以自动定位最新产物>"
            )
        logger.info(f"抓取完成，新增 {len(new_articles)} 篇文章")
        
    elif args.command == 'process':
        logger.info("开始数据处理...")
        from scripts.dataset.build_dataset import DatasetBuilder
        
        raw_data_dir = Path('data/raw')
        output_dir = Path('data/structured')
        
        builder = DatasetBuilder(raw_data_dir, output_dir)
        # --input 省略时自动定位最新抓取产物（与 full-pipeline 共用同一逻辑）
        raw_input = Path(args.input) if args.input else find_latest_raw_file(raw_data_dir)
        logger.info(f"输入原始数据: {raw_input}")
        # --output 仅取文件名：数据集固定写入 data/structured/（见 build_dataset.run_full_pipeline）
        builder.run_full_pipeline(raw_input, args.output)
        logger.info(f"数据处理完成: {output_dir / Path(args.output).name}")
        
    elif args.command == 'index':
        logger.info("开始构建索引...")
        from scripts.dataset.build_index import IndexBuilder
        
        builder = IndexBuilder(Path('data'))
        
        with open(args.input, 'r', encoding='utf-8') as f:
            documents = [json.loads(line) for line in f if line.strip()]
        
        builder.build_index(documents)
        stats = builder.get_statistics()
        logger.info(f"索引构建完成，共 {stats['total_documents']} 篇文档")
        
    elif args.command == 'serve':
        logger.info(f"启动API服务，端口: {args.port}")
        # 初始化索引数据库（若不存在）
        from scripts.init_db import init_db
        init_db(Path('data'))
        import uvicorn
        from api.server import app
        uvicorn.run(app, host=args.host, port=args.port)
        
    elif args.command == 'search':
        from scripts.service.search import DocumentSearchService
        service = DocumentSearchService(Path('data/indexes/document_index.db'))
        result = service.search(keywords=args.keywords, category=args.category, limit=args.limit)
        print(f"\n找到 {result['result']['total']} 条结果:\n")
        for doc in result['result']['documents'][:args.limit]:
            print(f"  [{doc.get('date', '')}] {doc.get('title', '')[:60]}...")
            
    elif args.command == 'recommend':
        from scripts.service.search import StructureRecommendationService
        service = StructureRecommendationService(Path('knowledge/patterns'))
        result = service.recommend_structure(args.title, args.doc_type)
        print(f"\n推荐结构: {result.get('recommended_structure', {}).get('pattern_name', '通用结构')}")
        print(f"置信度: {result.get('recommended_structure', {}).get('confidence', 0):.2f}")
        
    elif args.command == 'outline':
        from scripts.service.document_builder import DocumentOutlineBuilder
        from scripts.service.search import DocumentSearchService

        # 接入检索服务，否则 related_documents / evidence 永远为空
        # （README 与 SKILL.md 承诺大纲输出包含“相关文献”与“参考证据”）
        db_path = Path('data/indexes/document_index.db')
        search_service = DocumentSearchService(db_path) if db_path.exists() else None
        if search_service is None:
            logger.warning("未找到索引库 data/indexes/document_index.db，"
                           "大纲将不包含相关文献与证据（先运行 init-example 或 crawl+index）")

        builder = DocumentOutlineBuilder(Path('knowledge/patterns'),
                                        search_service=search_service)
        
        outline = builder.build_document_outline(
            topic=args.topic,
            requirement=args.requirement,
            doc_type=args.doc_type
        )
        
        if args.output:
            with open(args.output, 'w', encoding='utf-8') as f:
                json.dump(outline, f, ensure_ascii=False, indent=2)
            print(f"大纲已保存到: {args.output}")
        else:
            print(json.dumps(outline, ensure_ascii=False, indent=2))
        
    elif args.command == 'full-pipeline':
        logger.info("="*60)
        logger.info("执行完整数据流程")
        logger.info("="*60)
        
        # Step 1: 抓取
        logger.info("\n[Step 1/4] 抓取数据...")
        from scripts.crawler.update_recent import UpdateCrawler
        from scripts.crawler.base_crawler import CrawlerConfig
        
        config = CrawlerConfig()
        crawler = UpdateCrawler(config, Path('data/raw'))
        new_articles = crawler.update(args.days)
        logger.info(f"抓取完成，新增 {len(new_articles)} 篇文章")
        
        # Step 2: 处理
        logger.info("\n[Step 2/4] 处理数据...")
        from scripts.dataset.build_dataset import DatasetBuilder
        
        raw_data_dir = Path('data/raw')
        output_dir = Path('data/structured')
        
        builder = DatasetBuilder(raw_data_dir, output_dir)
        # 关键修复：crawl 实际写入 data/raw/new_articles_<时间戳>.json，
        # 此前硬编码 data/raw/index/all_articles.json（该路径从不生成）导致
        # full-pipeline 必然 FileNotFoundError。统一由 find_latest_raw_file 定位。
        raw_input = find_latest_raw_file(raw_data_dir)
        logger.info(f"使用抓取产物: {raw_input}")
        # 传入文件名（而非路径）：数据集由 DatasetBuilder 统一写入 output_dir
        processed_docs, stats = builder.run_full_pipeline(
            raw_input,
            'documents.jsonl'
        )
        logger.info(f"处理完成，共 {len(processed_docs)} 篇文档")
        
        # Step 3: 构建索引
        logger.info("\n[Step 3/4] 构建索引...")
        from scripts.dataset.build_index import IndexBuilder
        
        index_builder = IndexBuilder(Path('data'))
        index_builder.build_index(processed_docs)
        index_stats = index_builder.get_statistics()
        logger.info(f"索引构建完成，共 {index_stats['total_documents']} 篇文档")
        
        # Step 4: 输出总结
        logger.info("\n[Step 4/4] 流程完成")
        logger.info("="*60)
        logger.info(f"总文档数: {index_stats['total_documents']}")
        logger.info(f"按分类: {index_stats['by_category']}")
        logger.info(f"按类型: {index_stats['by_type']}")
        logger.info("="*60)


if __name__ == '__main__':
    main()
