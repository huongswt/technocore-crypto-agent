"""24/12: vi it tien, miner dau danh sach doi coc cao hon so du -> thu miner re hon phia sau, khong dung ca luot."""
from decimal import Decimal

import test_flop_direct as t
from test_flop_direct import three_miners, env  # noqa: F401
from test_fork_breaker import _patched_core


def _go(monkeypatch, tmp_path, cost, bal):
    fd, out = _patched_core(tmp_path)
    assert "fork patch: vi it thi thu miner re hon applied" in out
    monkeypatch.setattr(t, "fd", fd)
    import fork_strict
    monkeypatch.setattr(fork_strict, "reason", lambda *a, **k: "")       # khong doc explorer that
    monkeypatch.setenv("FLOP_DIRECT_MAX_PER_RUN", "1")
    monkeypatch.setenv("FLOP_DIRECT_PRICE_PER_GN", "0.0001")     # coc = minEscrow cua offer
    asked = []

    def offers(miner, mh):
        asked.append(miner)
        return [t.offer(miner=miner, model_hash=mh or t.MH, min_escrow=int(Decimal(cost[miner]) * 10 ** 18))]
    monkeypatch.setattr("time.sleep", lambda s: None)               # vong quet kenh cho explorer 8 s
    cli, st = t.MultiCLI(), {}
    return t.step(st, cli, balance_fn=lambda a: Decimal(bal), offers_fn=offers), asked, st


def test_expensive_first_miner_does_not_stop_the_run(monkeypatch, tmp_path, three_miners):  # noqa: F811
    r, asked, _ = _go(monkeypatch, tmp_path, {t.MINER: "1.15", t.M2: "0.5", t.M3: "1.0"}, "1.3")   # 0.8 kha dung
    assert r["outcome"] == "opened", (r.get("reason"), asked)
    assert asked[:2] == [t.MINER, t.M2]


def test_all_miners_too_expensive_is_still_low_balance(monkeypatch, tmp_path, three_miners):  # noqa: F811
    r, asked, st = _go(monkeypatch, tmp_path, dict.fromkeys((t.MINER, t.M2, t.M3), "1.15"), "1.3")
    assert r["outcome"] == "low_balance" and len(set(asked)) == 3 and not r.get("opened")
    assert not any(m.get("wait_until") for m in st[t.fd.KEY]["miners"].values())
