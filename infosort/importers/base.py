"""导入器公共类型与字段容错工具。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..subtitles import Segment, segments_text


@dataclass
class ImportedItem:
    platform: str = "web"
    title: str = ""
    url: str = ""
    platform_item_id: str = ""
    author: str = ""
    duration_sec: int | None = None
    published_at: Any = None
    collection: str | None = None
    content: str = ""
    description: str = ""
    content_type: str = "none"
    lang: str | None = None
    segments: list[Segment] = field(default_factory=list)
    kind: str = ""
    source_tool: str = ""
    media_path: str = ""

    def with_content(
        self, content: str, content_type: str, lang: str | None = None
    ) -> ImportedItem:
        self.content = content
        self.content_type = content_type if content else "none"
        self.lang = lang
        return self

    def with_segments(self, segments: list[Segment], lang: str | None = None) -> ImportedItem:
        self.segments = segments
        self.content = segments_text(segments)
        self.content_type = "subtitle" if segments else "none"
        self.lang = lang
        return self


@dataclass
class ImportResult:
    items: list[ImportedItem] = field(default_factory=list)
    files: int = 0
    source_tool: str = ""
    warnings: list[str] = field(default_factory=list)

    def merge(self, other: ImportResult) -> ImportResult:
        self.items.extend(other.items)
        self.files += other.files
        self.warnings.extend(other.warnings)
        return self


def pick(mapping: dict, *names: str, default: Any = None) -> Any:
    """按别名取值，忽略大小写；空字符串也当作没有。"""
    if not isinstance(mapping, dict):
        return default
    lowered = {str(k).lower(): v for k, v in mapping.items()}
    for name in names:
        value = lowered.get(name.lower())
        if value not in (None, ""):
            return value
    return default
