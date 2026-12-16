import fork_pick_miners as p

NOW = 10_000_000_000.0


def ch(esc, status, age_min=60):
    return {"openedAt": NOW - age_min * 6e4, "escrow": str(int(esc * 1e18)), "paymentStatus": status}


def test_few_big_keeps_score():
    rows = [ch(100, "REFUNDED")] * 3 + [ch(5, "PAID")] * 20
    assert p.big_adjust(0.8, rows, NOW) == 0.8


def test_big_failing_miner_dropped():
    rows = [ch(100, "PAID")] * 4 + [ch(100, "REFUNDED")] * 10 + [ch(5, "PAID")] * 100
    assert p.big_adjust(0.7, rows, NOW) is None


def test_big_rate_lowers_score():
    rows = [ch(100, "PAID")] * 5 + [ch(100, "REFUNDED")] * 3
    assert abs(p.big_adjust(0.9, rows, NOW) - 7 / 12) < 1e-9


def test_good_big_does_not_raise_score():
    rows = [ch(200, "PAID")] * 19
    assert p.big_adjust(0.7, rows, NOW) == 0.7


def test_young_big_ignored():
    rows = [ch(100, "LOCKED", age_min=10)] * 10
    assert p.big_adjust(0.8, rows, NOW) == 0.8


def test_qwen3_32b_excluded_by_default():
    assert any(x in "qwen/qwen3-32b-fp8" for x in p.EXCLUDE_MODELS)
    assert not any(x in "qwen/qwen3-14b" for x in p.EXCLUDE_MODELS)
