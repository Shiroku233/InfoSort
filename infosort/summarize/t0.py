"""T0 抽取式摘要：零模型、可解释、带时间戳（docs/04 §3.2、docs/07）。

规则：开头/结尾句 + 转折/结论句 + 高频关键词 + 按时间窗抽样；不编造、不推断。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..config import MAX_POINTS_BY_STYLE
from ..subtitles import Segment
from ..text import split_sentences, strip_markdown, timestamp_label, truncate
from ..tokenize import keywords

_CUE = re.compile(
    r"因此|所以|但是|不过|关键是|核心|重点|总结|综上|总之|第一|第二|第三|首先|其次|最后|"
    r"建议|注意|意味着|本质上|问题在于|方法|步骤|结论|关键"
)
_LIMIT = re.compile(r"局限|缺点|不足|问题在于|风险|但是|不过")
_DIGIT = re.compile(r"\d")
_PUNCT = re.compile(r"[\s，。！？、；：\"'（）()\[\]【】,.!?;:]+")


@dataclass
class Point:
    text: str
    ts: str = ""
    ts_ms: int | None = None
    score: float = 0.0


@dataclass
class Section:
    label: str
    text: str
    ts: str = ""
    score: float = 0.0
    ts_ms: int | None = None


@dataclass
class Topic:
    """按主题归类的原文要点（提纲式笔记）。"""

    title: str
    points: list[Point] = field(default_factory=list)
    intro: str = ""


@dataclass
class T0Result:
    one_liner: str
    points: list[Point] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)
    quote: Point | None = None
    limitations: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    info_insufficient: bool = False
    strength: float = 0.0
    # T1 笔记专用（T0 留空）
    background: str = ""
    topics: list[Topic] = field(default_factory=list)
    steps: list[Section] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    terms: list[tuple[str, str]] = field(default_factory=list)


def summarize(
    title: str,
    text: str,
    segments: list[Segment] | None = None,
    style: str = "standard",
) -> T0Result:
    title = (title or "").strip()
    text = strip_markdown(text or "")
    if not text:
        return T0Result(
            one_liner="没有字幕/正文，仅能做标题级提示（信息不足）。",
            limitations=["没有字幕/正文，无法判断内容质量；建议先补字幕或正文。"],
            info_insufficient=True,
        )

    # 1) 句子 + 时间戳；去掉字幕重复行
    pairs = _sentences_with_ts(text, segments)
    scored: list[tuple[int, str, int | None, float]] = []
    seen: set[str] = set()
    for index, (sentence, ts) in enumerate(pairs):
        key = _PUNCT.sub("", sentence)
        if not key or key in seen:
            continue
        seen.add(key)
        score = _score(sentence, title)
        if score <= 0:
            continue
        scored.append((index, sentence, ts, score))

    if not scored:
        return T0Result(
            one_liner=truncate(title or text, 60),
            limitations=["原文内容过短，无法抽取要点。"],
            info_insufficient=True,
        )

    keywords_found = keywords(title + "\n" + text, 5)
    scored.sort(key=lambda item: item[3], reverse=True)

    # 2) 要点：按分数取前 N，再按原文顺序排列
    max_points = MAX_POINTS_BY_STYLE.get(style, 7)
    picked = _pick_diverse(scored, max_points)
    picked.sort(key=lambda item: item[0])
    points = [
        Point(text=_point_text(sentence, style), ts=_ts_label(ts), ts_ms=ts, score=score)
        for _, sentence, ts, score in picked
    ]

    one_liner = _one_liner(title, scored[0][1])
    strength = scored[0][3]

    # 3) 分节：按时间窗（有字幕）或字符块
    sections = _sections(pairs, title)

    # 4) 原话：短且高分、不同于一句话结论
    quote = _quote(scored, one_liner)

    # 5) 局限/疑问：原文里的转折句；没有就明说
    limitations = _limitations(pairs)
    return T0Result(
        one_liner=one_liner,
        points=points,
        sections=sections,
        quote=quote,
        limitations=limitations,
        keywords=keywords_found,
        strength=strength,
    )


# -- 内部 ------------------------------------------------------------------
def _sentences_with_ts(text: str, segments: list[Segment] | None) -> list[tuple[str, int | None]]:
    pairs: list[tuple[str, int | None]] = []
    if segments:
        for segment in segments:
            for sentence in split_sentences(segment.text):
                pairs.append((sentence, segment.start_ms))
    else:
        for sentence in split_sentences(text):
            pairs.append((sentence, None))
    return pairs


def _score(sentence: str, title: str) -> float:
    length = len(sentence)
    if length < 8 or length > 220:
        return 0.0
    score = 1.0
    if _CUE.search(sentence):
        score += 2.0
    if 18 <= length <= 120:
        score += 1.5
    if _DIGIT.search(sentence):
        score += 0.8
    if title and any(ch in sentence for ch in set(title) if "\u4e00" <= ch <= "\u9fff"):
        score += 0.3
    return score


def _pick_diverse(
    scored: list[tuple[int, str, int | None, float]], limit: int
) -> list[tuple[int, str, int | None, float]]:
    picked: list[tuple[int, str, int | None, float]] = []
    for candidate in scored:
        sentence = candidate[1]
        if any(_similar(sentence, other[1]) for other in picked):
            continue
        picked.append(candidate)
        if len(picked) >= limit:
            break
    return picked


def _similar(a: str, b: str) -> bool:
    sa, sb = set(_PUNCT.sub("", a)), set(_PUNCT.sub("", b))
    if not sa or not sb:
        return False
    return len(sa & sb) / len(sa | sb) > 0.75


def _point_text(sentence: str, style: str) -> str:
    limit = 44 if style == "brief" else 90
    return truncate(sentence, limit)


def _one_liner(title: str, sentence: str) -> str:
    text = truncate(sentence, 60).rstrip("；;，,：: ")
    if title and title not in text and len(text) < 20:
        return truncate(f"{title}：{text}", 60)
    return text


def _sections(pairs: list[tuple[str, int | None]], title: str) -> list[Section]:
    if not pairs:
        return []
    timed = any(ts is not None for _, ts in pairs)
    windows: dict[int, list[tuple[str, int | None]]] = {}
    for index, (sentence, ts) in enumerate(pairs):
        if timed and ts is not None:
            key = ts // 300_000
        else:
            key = index // 12
        windows.setdefault(key, []).append((sentence, ts))

    candidates: list[Section] = []
    for key, window in windows.items():
        best = max(window, key=lambda item: _score(item[0], title))
        sentences = [s for s, _ in window if 12 <= len(s) <= 120][:4]
        if not sentences:
            continue
        text = truncate("".join(sentences[:3]), 220)
        ts = window[0][1]
        label = _ts_label(ts) if ts is not None else f"第{key + 1}段"
        candidates.append(Section(label=label, text=text, ts=label, score=_score(best[0], title)))

    candidates.sort(key=lambda section: section.score, reverse=True)
    top = candidates[:4]
    top.sort(key=lambda section: section.label)
    return top


def _quote(scored: list[tuple[int, str, int | None, float]], one_liner: str) -> Point | None:
    for _, sentence, ts, score in scored:
        if 10 <= len(sentence) <= 80 and score >= 2.0 and sentence not in one_liner:
            return Point(text=sentence, ts=_ts_label(ts), ts_ms=ts, score=score)
    return None


def _limitations(pairs: list[tuple[str, int | None]]) -> list[str]:
    found = [
        truncate(sentence, 90)
        for sentence, _ in pairs
        if _LIMIT.search(sentence) and 10 <= len(sentence) <= 120
    ]
    if found:
        return list(dict.fromkeys(found))[:2]
    return ["原文没有明确写局限；T0 只做抽取，未做判断。"]


def _ts_label(ts_ms: int | None) -> str:
    if ts_ms is None:
        return ""
    return f"[{timestamp_label(ts_ms // 1000)}]"
