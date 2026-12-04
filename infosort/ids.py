"""ID 规则（docs/05 §2）：ULID 主键、8 位短 id、source_ref。"""

from __future__ import annotations

from ulid import ULID


def new_ulid() -> str:
    """生成 26 位 Crockford Base32 ULID（时间有序）。"""
    return str(ULID())


def short_id(item_id: str) -> str:
    """文件名用的 8 位短 id：item_id 后 8 位小写。"""
    return item_id[-8:].lower()


def summary_id() -> str:
    return "sum_" + new_ulid()


def run_id() -> str:
    return new_ulid()


def import_batch_id() -> str:
    return new_ulid()


def collection_id() -> str:
    return new_ulid()


def source_ref(platform: str, kind: str, native_id: str) -> str:
    """跨平台引用：platform:kind:native_id，例如 bilibili:video:BV1xx。"""
    return f"{platform}:{kind}:{native_id}"
