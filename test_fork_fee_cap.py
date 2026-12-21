import importlib, os
from decimal import Decimal


def test_fee_cap_for_1_flop(monkeypatch, tmp_path):
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "1")
    import fork_fee_mode as f
    importlib.reload(f)
    assert 9 <= f.fee_cap_mult() <= 9.1
    env = tmp_path / "e"; env.write_text("")
    monkeypatch.setenv("GITHUB_ENV", str(env))
    monkeypatch.setattr(f, "read_mult", lambda: Decimal(55))
    f.main()
    assert "FLOP_DIRECT_MAX_FEE_MULT=9\n" in env.read_text()
    env.write_text("")
    monkeypatch.setattr(f, "read_mult", lambda: Decimal(5))
    f.main()
    assert "FLOP_DIRECT_MAX_FEE_MULT=9\n" in env.read_text()


def test_high_fee_blocks_all_sessions(monkeypatch, tmp_path):
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "1")
    import fork_fee_mode as f
    importlib.reload(f)
    env = tmp_path / "e"; env.write_text("")
    monkeypatch.setenv("GITHUB_ENV", str(env))
    monkeypatch.setattr(f, "read_mult", lambda: Decimal(40))
    f.main()
    lines = [l for l in env.read_text().splitlines() if l.startswith("FORK_FEE_RESERVE=")]
    assert lines[-1] == "FORK_FEE_RESERVE=1000000"
    env.write_text("")
    monkeypatch.setattr(f, "read_mult", lambda: Decimal(5))
    f.main()
    assert "FORK_FEE_RESERVE=1000000" not in env.read_text()


def test_fee_pct_22_gives_20x(monkeypatch):
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "1")
    monkeypatch.setenv("FORK_FEE_PCT", "0.22")
    import fork_fee_mode as f
    importlib.reload(f)
    assert 19.9 <= f.fee_cap_mult() <= 20.1


def test_rich_wallet_gets_50x(monkeypatch):
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "1")
    monkeypatch.setenv("FORK_FEE_PCT", "0.22")
    monkeypatch.setenv("FORK_FEE_PCT_RICH", "0.55")
    import fork_fee_mode as f
    importlib.reload(f)
    monkeypatch.setattr(f, "read_balance", lambda: Decimal("113"))
    assert 49.9 <= f.fee_cap_mult() <= 50.1


def test_poor_or_unknown_wallet_stays_20x(monkeypatch):
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "1")
    monkeypatch.setenv("FORK_FEE_PCT", "0.22")
    monkeypatch.setenv("FORK_FEE_PCT_RICH", "0.55")
    import fork_fee_mode as f
    for bal in (Decimal("9"), None):   # chu vi 21/12: moc vi giau 10 FLOP
        importlib.reload(f)
        monkeypatch.setattr(f, "read_balance", lambda b=bal: b)
        assert 19.9 <= f.fee_cap_mult() <= 20.1


def test_rich_wallet_100x(monkeypatch):   # chu vi 18/12 13:40
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "1")
    monkeypatch.setenv("FORK_FEE_PCT", "0.22")
    monkeypatch.setenv("FORK_FEE_PCT_RICH", "1.10")
    import fork_fee_mode as f
    importlib.reload(f)
    monkeypatch.setattr(f, "read_balance", lambda: Decimal("113"))
    assert 99.9 <= f.fee_cap_mult() <= 100.1
