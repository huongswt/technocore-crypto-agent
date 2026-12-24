"""24/12: tran he so phi = muc chu vi chot, khong theo so vua doc (phi nhay 85x -> 100x trong luc mo)."""
from decimal import Decimal

import fork_fee_mode as f


def _run(monkeypatch, tmp_path, mult, balance):
    env = tmp_path / "env"
    env.write_text("")
    monkeypatch.setenv("GITHUB_ENV", str(env))
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.setenv("FORK_FEE_PCT", "0.22")
    monkeypatch.setenv("FORK_FEE_PCT_RICH", "1.10")
    monkeypatch.setattr(f, "SDK_CAP", "95")
    monkeypatch.setattr(f, "_BAL", [])
    monkeypatch.setattr(f, "read_balance", lambda: Decimal(balance))
    monkeypatch.setattr(f, "read_mult", lambda: Decimal(mult))
    monkeypatch.setattr(f, "breaker_check", lambda: "")
    f.main()
    return env.read_text().split()


def test_ceiling_is_the_owner_cap_when_fee_is_lower_now(monkeypatch, tmp_path):
    out = _run(monkeypatch, tmp_path, "85", "15.33")
    assert "FLOP_DIRECT_MAX_FEE_MULT=100" in out and f"FORK_FEE_RESERVE={f.reserve(Decimal(100))}" in out


def test_ceiling_never_exceeds_the_owner_cap(monkeypatch, tmp_path):
    assert "FLOP_DIRECT_MAX_FEE_MULT=100" in _run(monkeypatch, tmp_path, "100", "15.33")


def test_small_wallet_keeps_the_20x_cap(monkeypatch, tmp_path):
    assert "FLOP_DIRECT_MAX_FEE_MULT=20" in _run(monkeypatch, tmp_path, "15", "6")
    assert "FORK_FEE_RESERVE=1000000" in _run(monkeypatch, tmp_path, "85", "6")
