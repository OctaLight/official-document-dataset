#!/usr/bin/env python3
"""
文档类型推断（单一事实来源）

背景：`StructureRecommendationService` 与 `DocumentOutlineBuilder` 此前各自维护一份
`_infer_doc_type` 关键词表，两者词条与返回的默认值都不一致（例如
"关于推进人工智能产业发展" 在前者得到 '其他'、在后者得到 '讲话'），
导致同一标题走 recommend 和走 outline 会推荐出不同的结构模式。

本模块提供唯一实现，两个服务统一调用。
"""

import logging
from typing import Dict, List, Tuple

logger = logging.getLogger(__name__)

# 推断规则按顺序匹配：越具体的类型排在越前面。
# 注意：'指示' 必须早于 '讲话'，因为 "重要讲话并作出指示" 这类标题
# 同时包含两者，而指示类结构（instruction_v1）与讲话类（speech_v1）差异明显。
# '总结' 放在最前：像 "2026年12月党建工作总结" 这类标题没有其他类型词，
# 必须优先命中总结模式（summary_v1），否则会落到通用结构。
# 仅在标题明确是讲话/会议等且不含"总结"时才走相应类型——"总结讲话"
# 会因先命中"总结"而归为总结类，这是可接受的，因为总结体例更贴合写作意图。
TYPE_KEYWORDS: List[Tuple[str, List[str]]] = [
    ('总结', ['总结', '工作总结', '述职', '小结', '工作汇报']),
    ('函电', ['函电', '贺信', '唁电', '复函', '致信']),
    ('指示', ['指示', '批示']),
    ('会见', ['会见', '会谈', '会晤', '通话']),
    ('出访', ['出访', '访问', '出席', '参加']),
    ('考察', ['考察', '调研', '视察', '看望']),
    ('文章', ['文章', '论述', '阐述', '署名文章']),
    ('会议', ['会议', '座谈', '研讨', '部署', '座谈会']),
    ('讲话', ['讲话', '强调', '指出', '提出']),
]

# 无法从标题判定类型时使用的默认值。
# recommend 与 outline 共用此默认值，保证两端结果一致。
DEFAULT_DOC_TYPE = '其他'

# outline 场景下，"完全看不出类型" 时更希望得到讲话结构（讲话是最通用的公文形态）。
# 通过 fallback_doc_type 参数由调用方指定，避免在此处硬编码。


def infer_doc_type(text: str, fallback: str = DEFAULT_DOC_TYPE) -> str:
    """根据标题/主题文本推断文档类型。

    Args:
        text: 标题或主题文本
        fallback: 未命中任何关键词时返回的类型

    Returns:
        文档类型字符串；text 为空时返回 fallback
    """
    if not text:
        return fallback

    for doc_type, keywords in TYPE_KEYWORDS:
        for keyword in keywords:
            if keyword in text:
                return doc_type

    return fallback