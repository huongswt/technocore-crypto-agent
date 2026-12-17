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
