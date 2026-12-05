"""导入器分发：按文件类型/文件夹内容选合适的导入器（docs/03 §3.1）。"""

from __future__ import annotations

import json
from pathlib import Path

from . import bili_shelf, generic_json, markdown_importer, ytdlp, zhihu_html
from .base import ImportResult

JSON_SUFFIX = ".json"


def load(path: str | Path) -> ImportResult:
    """导入一个文件或文件夹；文件夹会递归扫描并混合多种格式。"""
    p = Path(path)
    if not p.exists():
        return ImportResult(warnings=[f"路径不存在：{p}"])
    if p.is_dir():
        return _load_dir(p)
    return _load_file(p)


def _load_dir(folder: Path) -> ImportResult:
    merged = ImportResult(source_tool="mixed")
    handled = 0
    if any(folder.rglob("*.info.json")):
        merged.merge(ytdlp.load(folder))
        handled += 1
    markdown_files = list(folder.rglob("*.md"))
    if markdown_files:
        merged.merge(markdown_importer.load(folder))
        handled += 1
    for json_file in sorted(folder.rglob("*.json")):
        if json_file.name.endswith(".info.json"):
            continue
        merged.merge(_load_json(json_file))
        handled += 1
    for csv_file in sorted(folder.rglob("*.csv")):
        merged.merge(bili_shelf.load(csv_file))
        handled += 1
    html_files = [f for f in folder.rglob("*") if f.suffix.lower() in {".html", ".htm"}]
    if html_files:
        for html_file in sorted(html_files):
            merged.merge(zhihu_html.load(html_file))
        handled += 1
    if not handled:
        merged.warnings.append(f"{folder}: 没有可识别的 .json/.csv/.md/.html/.info.json")
    return merged


def _load_file(p: Path) -> ImportResult:
    suffix = p.suffix.lower()
    if p.name.endswith(".info.json"):
        return ytdlp.load(p)
    if suffix == JSON_SUFFIX:
        return _load_json(p)
    if suffix == ".csv":
        return bili_shelf.load(p)
    if suffix == ".md":
        return markdown_importer.load(p)
    if suffix in {".html", ".htm"}:
        return zhihu_html.load(p)
    return ImportResult(warnings=[f"不支持的格式：{p.name}"])


def _load_json(p: Path) -> ImportResult:
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig", errors="replace"))
    except json.JSONDecodeError as exc:
        return ImportResult(warnings=[f"{p.name}: JSON 解析失败（{exc}）"])
    if generic_json.is_contract(data):
        return generic_json.load(p)
    return bili_shelf.load(p)
