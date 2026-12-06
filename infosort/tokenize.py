"""中文分词：写 FTS5 索引用 jieba 预分词（已定决策，不用 trigram）。"""

from __future__ import annotations

import logging
import re
from collections import Counter

import jieba

jieba.setLogLevel(logging.WARNING)

_TOKEN_OK = re.compile(r"^[\u4e00-\u9fffa-zA-Z][\u4e00-\u9fffa-zA-Z0-9]*$")

_STOPWORDS = {
    "的",
    "了",
    "是",
    "在",
    "和",
    "与",
    "就",
    "都",
    "而",
    "及",
    "或",
    "一个",
    "这个",
    "那个",
    "我们",
    "你们",
    "他们",
    "自己",
    "什么",
    "怎么",
    "可以",
    "没有",
    "不是",
    "还是",
    "但是",
    "所以",
    "因为",
    "如果",
    "然后",
    "这样",
    "那样",
    "一些",
    "很多",
    "非常",
    "就是",
    "这种",
    "时候",
    "今天",
    "大家",
    "可能",
    "应该",
    "觉得",
    "知道",
    "看到",
    "说",
    "做",
    "the",
    "a",
    "an",
    "and",
    "or",
    "of",
    "to",
    "in",
    "is",
    "it",
    "for",
    "on",
    "with",
    "as",
}


def tokens(text: str) -> list[str]:
    if not text:
        return []
    return [
        w.strip().lower()
        for w in jieba.cut(text)
        if w.strip() and _TOKEN_OK.match(w.strip()) and w.strip().lower() not in _STOPWORDS
    ]


def search_text(text: str) -> str:
    """FTS5 索引文本：空格分隔的中文词 + 英文词。"""
    return " ".join(tokens(text))


def keywords(text: str, topk: int = 5) -> list[str]:
    """高频关键词（T0 用；不依赖 idf 语料）。"""
    counts = Counter(tokens(text))
    return [w for w, _ in counts.most_common(topk * 3) if len(w) >= 2][:topk]
