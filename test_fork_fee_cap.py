import importlib, os
from decimal import Decimal


def test_fee_cap_for_2_flop(monkeypatch, tmp_path):
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "2")
    import fork_fee_mode as f
    importlib.reload(f)
    assert 18 <= f.fee_cap_mult() <= 18.2
    env = tmp_path / "e"; env.write_text("")
    monkeypatch.setenv("GITHUB_ENV", str(env))
    monkeypatch.setattr(f, "read_mult", lambda: Decimal(55))
    f.main()
    assert "FLOP_DIRECT_MAX_FEE_MULT=18\n" in env.read_text()
    env.write_text("")
    monkeypatch.setattr(f, "read_mult", lambda: Decimal(5))
    f.main()
    assert "FLOP_DIRECT_MAX_FEE_MULT=18\n" in env.read_text()
