"""时间处理：DB 存 UTC，展示按本地时区（docs/05 §3 + 已定决策）。"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta, timezone

_EPOCH_MIN = 1_000_000_000  # 2001-09-09，小于它的纯数字更可能是 YYYYMMDD


def utc_now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def utc_now_iso() -> str:
    return to_iso_z(utc_now())


def to_iso_z(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_datetime(value: object) -> str | None:
    """把多种时间表示统一成 UTC ISO8601（Z 结尾）；解析不了返回 None。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return _from_epoch(float(value))
    text = str(value).strip()
    if not text:
        return None
    if re.fullmatch(r"\d{10,13}", text):
        number = float(text)
        return _from_epoch(number / 1000 if len(text) == 13 else number)
    if re.fullmatch(r"\d{8}", text):
        try:
            return to_iso_z(datetime.strptime(text, "%Y%m%d").replace(tzinfo=UTC))
        except ValueError:
            return None
    candidate = text.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(candidate)
        return to_iso_z(dt)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y/%m/%d", "%Y年%m月%d日"):
        try:
            return to_iso_z(datetime.strptime(text, fmt).replace(tzinfo=UTC))
        except ValueError:
            continue
    return None


def _from_epoch(seconds: float) -> str | None:
    try:
        return to_iso_z(datetime.fromtimestamp(seconds, tz=UTC))
    except (OverflowError, OSError, ValueError):
        return None


def local_display(iso: str | None, tz_offset_min: int | None = None) -> str:
    """把 UTC ISO 转成本地可读形式；无时区信息按 +08:00 解释（docs/05 §3）。"""
    if not iso:
        return ""
    dt = _parse_any(iso)
    if dt is None:
        return ""
    if tz_offset_min is None:
        dt = dt.astimezone()
    else:
        dt = dt.astimezone(timezone(timedelta(minutes=tz_offset_min)))
    return dt.isoformat(timespec="seconds")


def _parse_any(iso: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        return None
    if dt.tzinfo is None:
        # 无时区按 +08:00 解释，标 assumed（docs/05 §3）；此处仅展示，不写库
        dt = dt.replace(tzinfo=timezone(timedelta(hours=8)))
    return dt


def local_date(iso: str | None) -> date | None:
    shown = local_display(iso)
    if not shown:
        return None
    return datetime.fromisoformat(shown).date()


def date_stamp(iso: str | None) -> str:
    d = local_date(iso) or datetime.now().date()
    return d.isoformat()


def today_stamp() -> str:
    return datetime.now().date().isoformat()
