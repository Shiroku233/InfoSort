"""文本工具：URL 规范化、文件名清洗、时长解析、分句分块、编码识别。"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from charset_normalizer import from_bytes

# 平台追踪参数：整段丢弃（docs/05 §3）
_TRACKING_EXACT = {
    "spm",
    "spm_id_from",
    "from_source",
    "vd_source",
    "share_source",
    "share_medium",
    "share_plat",
    "share_tag",
    "unique_k",
    "buvid",
    "timestamp",
}
_TRACKING_PREFIX = ("utm_", "share_")

_PLATFORM_HOSTS = {
    "bilibili": ("bilibili.com", "b23.tv"),
    "zhihu": ("zhihu.com",),
    "xhs": ("xiaohongshu.com", "xhslink.com"),
    "douyin": ("douyin.com", "iesdouyin.com"),
}

CHUNK_CHARS_DEFAULT = 4000

_SENT_SPLIT = re.compile(r"(?<=[。！？!?；;])\s*|\n+")
_MD_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+.*$", re.MULTILINE)
_MD_FENCE = re.compile(r"```.*?```", re.DOTALL)
_MD_HR = re.compile(r"^\s*([-*_]\s*){3,}$", re.MULTILINE)
_MD_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_MD_QUOTE = re.compile(r"^\s*>\s?", re.MULTILINE)
_MD_LIST = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+", re.MULTILINE)
_BAD_FILENAME = re.compile(r'[\\/:*?"<>|\r\n\t\x00-\x1f]')
_SPACES = re.compile(r"\s+")
_BV = re.compile(r"(BV[0-9A-Za-z]{10})")
_AV = re.compile(r"(?:^|/)(av\d+)", re.IGNORECASE)


def is_tracking_param(key: str) -> bool:
    k = key.lower()
    return k in _TRACKING_EXACT or k.startswith(_TRACKING_PREFIX)


def normalize_url(url: str | None) -> str:
    """规范化 URL：只留 http/https、去 tracking 参数、去 fragment、去尾部斜杠。

    解析失败时返回空串（由调用方标 unresolved）。
    """
    if not url:
        return ""
    url = url.strip()
    if not url:
        return ""
    parts = urlsplit(url)
    if parts.scheme.lower() not in {"http", "https"} or not parts.netloc:
        return ""
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not is_tracking_param(k)]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit(
        (parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), "")
    )


def timestamp_url(url: str, seconds: int) -> str:
    """给 B 站链接加 ?t=秒（保留原有参数，替换已有 t）。"""
    parts = urlsplit(url or "")
    if not parts.scheme or not parts.netloc:
        return url or ""
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "t"]
    query.append(("t", str(int(seconds))))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def detect_platform(url: str | None, explicit: str | None = None) -> str:
    if explicit:
        e = explicit.strip().lower()
        if e in {"bilibili", "b站", "bili"}:
            return "bilibili"
        if e in {"zhihu", "知乎"}:
            return "zhihu"
        if e in {"xhs", "xiaohongshu", "小红书"}:
            return "xhs"
        if e in {"douyin", "抖音"}:
            return "douyin"
        if e in {"web", "网页"}:
            return "web"
    host = (urlsplit(url or "").netloc or "").lower()
    for platform, suffixes in _PLATFORM_HOSTS.items():
        if any(host == s or host.endswith("." + s) for s in suffixes):
            return platform
    return "web"


def native_id_from_url(url: str) -> str:
    """从 URL 提取平台 ID（BV 号/av 号），拿不到就返回空串。"""
    m = _BV.search(url or "")
    if m:
        return m.group(1)
    m = _AV.search(urlsplit(url or "").path)
    return m.group(1).lower() if m else ""


def sanitize_filename(name: str, max_len: int = 80) -> str:
    """去掉 Windows 非法字符、压缩空白、限长（docs/05 §6）。"""
    cleaned = _BAD_FILENAME.sub(" ", name or "")
    cleaned = _SPACES.sub(" ", cleaned).strip(" .")
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip(" .")
    return cleaned or "untitled"


def human_duration(seconds: int | None) -> str:
    if seconds is None or seconds < 0:
        return "未知"
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def timestamp_label(seconds: int | None) -> str:
    """引用时间戳格式：mm:ss（不足 1 小时补零），超过 1 小时为 hh:mm:ss。"""
    if seconds is None or seconds < 0:
        return ""
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def parse_duration(value: object) -> int | None:
    """把 1234 / "20:34" / "1:02:03" / "1h2m3s" / "12分34秒" 统一成秒。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value) if value >= 0 else None
    text = str(value).strip()
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text))
    m = re.fullmatch(r"(?:(\d+):)?(\d{1,2}):(\d{1,2})", text)
    if m:
        h, mi, s = (int(x) if x else 0 for x in m.groups())
        return h * 3600 + mi * 60 + s
    units = {"小时": 3600, "时": 3600, "h": 3600, "分钟": 60, "分": 60, "m": 60, "秒": 1, "s": 1}
    total = 0
    found = False
    for num, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(小时|时|分钟|分|秒|h|m|s)", text.lower()):
        total += int(float(num) * units[unit])
        found = True
    return total if found else None


def split_sentences(text: str) -> list[str]:
    """按中文/英文句末标点和换行切句，保留标点。"""
    parts = [p.strip() for p in _SENT_SPLIT.split(text or "")]
    return [p for p in parts if p]


def strip_markdown(text: str) -> str:
    """去掉 Markdown 结构（标题/围栏/图片/引用/list 前缀），只留可抽句的正文。"""
    text = _MD_FENCE.sub(" ", text or "")
    text = _MD_HEADING.sub("", text)
    text = _MD_HR.sub("", text)
    text = _MD_IMAGE.sub(" ", text)
    text = _MD_LINK.sub(r"\1", text)
    text = _MD_QUOTE.sub("", text)
    text = _MD_LIST.sub("", text)
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def chunk_text(text: str, size: int = CHUNK_CHARS_DEFAULT) -> list[str]:
    """按段落优先切成不超过 size 的块；超长段落硬切。"""
    text = (text or "").strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    chunks: list[str] = []
    buf = ""
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        if len(para) > size:
            if buf:
                chunks.append(buf)
                buf = ""
            for i in range(0, len(para), size):
                chunks.append(para[i : i + size])
            continue
        if len(buf) + len(para) + 2 > size:
            chunks.append(buf)
            buf = para
        else:
            buf = f"{buf}\n\n{para}" if buf else para
    if buf:
        chunks.append(buf)
    return chunks


def read_text_auto(path: str | Path) -> str:
    """读文本文件，自动识别编码（UTF-8/GBK 等），失败则替换解码。"""
    raw = Path(path).read_bytes()
    for encoding in ("utf-8-sig", "utf-8"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    best = from_bytes(raw).best()
    if best is not None:
        return str(best)
    return raw.decode("utf-8", errors="replace")


def truncate(text: str, limit: int) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"
