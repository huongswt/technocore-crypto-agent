"""24/12: miner dat luat nhung offer 1 FLOP vua bi gianh -> giu lai va hoi lai offer, khong bo ca luot."""
from decimal import Decimal

import flop_direct as fd
import fork_pick_miners as p

SRC = open("fork_patch.py", encoding="utf-8").read()
CODE = SRC[SRC.index("# --- fork: hoi lai offer (boc run_step) ---"):SRC.index("run_step = _fork_offer_wrap(run_step)\n'''")]


def _row(v):
    return {"offer": {"miner": "m", "minEscrow": str(int(Decimal(str(v)) * 10 ** 18))}, "minerSignature": "0x"}


def _ns():
    ns = dict(vars(fd))
    exec(CODE, ns)
    return ns


def _poll(answers, budget=240, left=9e9, cap="1.15"):
    t, calls = [0.0], []

    def fn(m, h):
        calls.append(m)
        return answers[min(len(calls) - 1, len(answers) - 1)]
    f = _ns()["_fork_offer_poll"](fn, Decimal(cap), lambda: t[0], lambda s: t.__setitem__(0, t[0] + s), lambda: left,
                                  lambda *a: None, budget=budget)
    return f, calls, t


def test_waits_for_a_cheap_offer():
    f, calls, _ = _poll([[], [_row(8.6)], [_row(8.6), _row(1)]])
    assert f("m", "h") == [_row(8.6), _row(1)] and len(calls) == 3


def test_cheap_offer_is_used_at_once():
    f, calls, t = _poll([[_row(1)]])
    assert f("m", "h") and len(calls) == 1 and t[0] == 0


def test_total_wait_is_bounded_and_deadline_respected():
    f, calls, t = _poll([[]], budget=30)
    for i in range(40):
        f(str(i), "h")
    assert t[0] <= 30 and len(calls) == 40 + 7
    f, calls, t = _poll([[]], left=600)
    f("m", "h")
    assert len(calls) == 1 and t[0] == 0


def test_wrap_only_when_wallet_can_pay(monkeypatch):
    seen = []
    run = _ns()["_fork_offer_wrap"](lambda st, **k: seen.append(k["offers_fn"]))
    fn = lambda m, h: []
    for v in ("0.1", "1.15"):
        monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", v)
        run({}, offers_fn=fn)
    assert seen[0] is fn and seen[1] is not fn


def _live(monkeypatch, rows):
    class R:
        def json(self): return {"ready": True, "model_identity": {"registry_model": "qwen/qwen3-14b"}}
    monkeypatch.setattr(p.requests, "post", lambda *a, **k: R())
    monkeypatch.setattr(p, "offer_feed", lambda: "https://x")
    monkeypatch.setattr(p, "hicap", lambda: set())
    monkeypatch.setattr(p, "NO_OFFER", set())
    monkeypatch.setattr(p, "get", lambda *a, **k: {"data": rows})
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "1.15")


def test_miner_without_offer_is_kept_only_when_asked(monkeypatch):
    _live(monkeypatch, [])
    assert p.live("m", "h") is None and not p.NO_OFFER
    assert p.live("m", "h", allow_empty=True) == "qwen/qwen3-14b" and p.NO_OFFER == {"m"}


def test_only_expensive_offers_still_dropped(monkeypatch):
    _live(monkeypatch, [_row(8.6)])
    assert p.live("m", "h", allow_empty=True) is None


def test_no_offer_and_no_history_is_dropped(monkeypatch):
    _live(monkeypatch, [])
    monkeypatch.setattr(p.fork_strict, "fetch", lambda *a, **k: [])
    monkeypatch.setattr(p, "snapshot_rank", lambda: {"m": 0})
    assert p.score("m h") is None
