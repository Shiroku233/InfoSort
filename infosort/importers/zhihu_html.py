"""知乎文章 HTML 导入：解析浏览器「另存为」的页面（P2a，只读用户导出的文件）。"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

from ..text import normalize_url
from .base import ImportedItem, ImportResult

SOURCE_TOOL = "Zhihu HTML"

_BLOCK_TAGS = {"p", "div", "section", "article", "header", "footer", "tr", "ul", "ol"}
_SKIP_TAGS = {"script", "style", "noscript", "svg", "nav", "aside"}
_HEADINGS = {"h1": "#", "h2": "##", "h3": "###", "h4": "####", "h5": "#####", "h6": "######"}


class _ZhihuParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.author = ""
        self.canonical = ""
        self.published = ""
        self.body: list[str] = []
        self._in_title = False
        self._title_parts: list[str] = []
        self._skip = 0
        self._content_depth = 0
        self._capture = False
        self._in_pre = False
        self._in_code = False
        self._line: list[str] = []

    # -- 元数据 ---------------------------------------------------------
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        data = {key: (value or "") for key, value in attrs}
        classes = data.get("class", "")
        if tag == "title":
            self._in_title = True
        if tag == "meta":
            name = (data.get("name") or data.get("property") or "").lower()
            content = data.get("content", "")
            if name in {"author", "article:author", "og:article:author"} and content:
                self.author = self.author or content.strip()
            if name in {"article:published_time", "og:published_time"} and content:
                self.published = self.published or content.strip()
        if tag == "link" and "canonical" in data.get("rel", "").lower():
            self.canonical = data.get("href", "")
        # 正文容器：知乎文章是 Post-RichText，兼容 article
        if not self._capture and (
            "Post-RichText" in classes or tag == "article" or "RichText" in classes
        ):
            self._capture = True
            self._content_depth = 1
        elif self._capture and tag not in {"br", "img", "meta", "link", "input"}:
            self._content_depth += 1

        if not self._capture:
            return
        if tag in _SKIP_TAGS:
            self._skip += 1
            return
        if self._skip:
            return
        if tag in _HEADINGS:
            self._newline(2)
            self._line.append(_HEADINGS[tag] + " ")
        elif tag == "li":
            self._newline(1)
            self._line.append("- ")
        elif tag == "blockquote":
            self._newline(1)
            self._line.append("> ")
        elif tag == "pre":
            self._newline(1)
            self._line.append("```")
            self._newline(1)
            self._in_pre = True
        elif tag == "code" and not self._in_pre:
            self._line.append("`")
            self._in_code = True
        elif tag == "br" or tag in _BLOCK_TAGS:
            self._newline(1)
        elif tag == "img" and data.get("src", "").startswith("http"):
            self._line.append(f"![]({data['src']})")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        if not self._capture:
            return
        if tag in _SKIP_TAGS and self._skip:
            self._skip -= 1
            return
        if self._skip:
            return
        if tag == "pre":
            self._in_pre = False
            self._newline(1)
            self._line.append("```")
            self._newline(2)
        elif tag == "code" and self._in_code:
            self._line.append("`")
            self._in_code = False
        elif tag in _BLOCK_TAGS or tag in _HEADINGS or tag in {"li", "blockquote", "pre"}:
            self._newline(1 if tag == "li" else 2)
        if tag not in {"br", "img", "meta", "link", "input"}:
            self._content_depth -= 1
            if self._content_depth <= 0:
                self._capture = False
                self._newline(2)

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title_parts.append(data)
            return
        if not self._capture or self._skip:
            return
        text = re.sub(r"\s+", " ", data)
        if not text.strip():
            return
        if self._line:
            self._line.append(text)
        else:
            self._line.append(text.lstrip())

    def _newline(self, count: int = 1) -> None:
        line = "".join(self._line).strip()
        if line:
            self.body.append(line)
        self._line = []
        if count >= 2 and self.body and self.body[-1] != "":
            self.body.append("")

    def finish(self) -> str:
        self._newline(2)
        text = "\n".join(self.body)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        return text

    @property
    def page_title(self) -> str:
        return re.sub(r"\s+", " ", "".join(self._title_parts)).strip()


def _native_id(url: str) -> str:
    match = re.search(r"/answer/(\d+)", url)
    if match:
        return f"answer-{match.group(1)}"
    match = re.search(r"/p/(\d+)", url)
    if match:
        return f"article-{match.group(1)}"
    return ""


def load(path: str | Path) -> ImportResult:
    p = Path(path)
    result = ImportResult(source_tool=SOURCE_TOOL)
    files = [p] if p.is_file() else sorted(p.rglob("*.htm*"))
    for html_file in files:
        result.files += 1
        try:
            raw = html_file.read_text(encoding="utf-8-sig", errors="replace")
        except OSError as exc:
            result.warnings.append(f"{html_file.name}: 读取失败（{exc}）")
            continue
        parser = _ZhihuParser()
        try:
            parser.feed(raw)
            parser.close()
        except Exception as exc:  # noqa: BLE001 - 坏 HTML 不拖垮整批
            result.warnings.append(f"{html_file.name}: HTML 解析失败（{exc}）")
            continue
        title = (parser.title or parser.page_title or html_file.stem).strip()
        title = re.sub(r"\s*-\s*知乎\s*$", "", title).strip()
        url = normalize_url(parser.canonical) or parser.canonical
        body = parser.finish()
        if not body:
            result.warnings.append(f"{html_file.name}: 没找到正文（需要知乎文章页的 HTML）")
            continue
        item = ImportedItem(
            platform="zhihu" if ("zhihu" in url or "知乎" in parser.page_title) else "web",
            title=title,
            url=url,
            platform_item_id=_native_id(url),
            author=parser.author,
            published_at=parser.published,
            kind="article",
            source_tool=SOURCE_TOOL,
        )
        item.with_content(body, "article")
        result.items.append(item)
    return result
