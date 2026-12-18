import fork_fee_mode as f

NOW = 1_800_000_000_000


def ch(min_ago, st="LOCKED"):
    return {"openedAt": NOW - min_ago * 60_000, "paymentStatus": st}


def test_four_failed_recent_trips():
    rows = [ch(10), ch(40), ch(43), ch(75)]   # moi nhat 10 phut (LOCKED <25' -> chua tinh hong)
    assert f.breaker(rows, NOW) == ""
    rows = [ch(30), ch(40), ch(43, "REFUNDED"), ch(75)]
    assert "tam dung" in f.breaker(rows, NOW)


def test_any_paid_does_not_trip():
    rows = [ch(30), ch(40), ch(43), ch(75), ch(100, "PAID")]
    assert f.breaker(rows, NOW) == ""


def test_pause_expires():
    rows = [ch(70), ch(80), ch(90), ch(100)]
    assert f.breaker(rows, NOW) == ""


def test_too_few_channels():
    assert f.breaker([ch(30), ch(40), ch(50)], NOW) == ""


def test_explorer_error_does_not_trip(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(f.requests, "get", boom)
    assert f.breaker_check() == ""
