from __future__ import annotations

from infosort.config import Policy
from infosort.policy import PolicyError, check, ensure_allowed, estimate


def _record(duration: int, chars: int = 1000, title: str = "t") -> dict:
    return {"id": "x", "title": title, "duration_sec": duration, "chars": chars}


def test_estimate_basic() -> None:
    policy = Policy()
    est = estimate([_record(600), _record(600)], policy, "standard")
    assert est.count == 2
    assert est.total_duration_sec == 1200
    assert est.output_files == 2
    assert est.llm_calls == 0
    assert est.chunks == 2


def test_estimate_digest_single_file() -> None:
    est = estimate([_record(600), _record(600)], Policy(), "digest")
    assert est.output_files == 1


def test_block_too_many_items() -> None:
    decision = check([_record(60) for _ in range(25)], Policy())
    assert not decision.ok
    assert any("最多 20 条" in e for e in decision.errors)


def test_block_long_single_item() -> None:
    decision = check([_record(100 * 60)], Policy())
    assert not decision.ok
    assert any("分 P" in e for e in decision.errors)


def test_total_duration_needs_confirm() -> None:
    records = [_record(10 * 60) for _ in range(13)]  # 130 分钟，单条 10 分钟
    decision = check(records, Policy())
    assert not decision.ok
    assert decision.needs_confirm
    confirmed = check(records, Policy(), confirm=True)
    assert confirmed.ok


def test_t1_call_cap() -> None:
    records = [_record(600, chars=24_000) for _ in range(20)]
    decision = check(records, Policy(), t1_enabled=True)
    assert not decision.ok
    assert any("T1 调用" in e for e in decision.errors)


def test_daily_run_cap() -> None:
    decision = check([_record(60)], Policy(), runs_today=10)
    assert not decision.ok
    assert any("每日上限" in e for e in decision.errors)


def test_long_text_warns_about_truncation() -> None:
    decision = check([_record(60, chars=100_000)], Policy())
    assert decision.ok
    assert decision.warnings


def test_ensure_allowed_raises() -> None:
    decision = check([_record(60) for _ in range(30)], Policy())
    try:
        ensure_allowed(decision)
    except PolicyError:
        pass
    else:  # pragma: no cover
        raise AssertionError("应该抛 PolicyError")
