"""24/12: miner dat luat nhung offer 1 FLOP vua bi gianh -> giu lai va hoi lai offer, khong bo ca luot."""
import os
from decimal import Decimal

import pytest

import flop_direct as fd
import fork_long_group
import fork_pick_miners as p

SRC = open("fork_patch.py", encoding="utf-8").read()
CODE = SRC[SRC.index("# --- fork: cho offer (boc run_step) ---"):SRC.index("run_step = _fork_offer_wrap(run_step)\n'''")]
HX = "0x" + "4" * 64
A, B = "5" + "A" * 47, "5" + "B" * 47


@pytest.fixture(autouse=True)
def _no_extra(monkeypatch):
    monkeypatch.setattr(fork_long_group, "extra_entries", lambda have: [])      # nhom 60 miner co test rieng


def _row(v):
    return {"offer": {"miner": "m", "minEscrow": str(int(Decimal(str(v)) * 10 ** 18))}, "minerSignature": "0x"}


def _ns():
    ns = dict(vars(fd))
    exec(CODE, ns)
    return ns


def _wait(fn, budget=240, left=9e9):
    t = [0.0]
    es = [(A, HX, "a"), (B, HX, "b")]
    hit = _ns()["_fork_wait_offer"](fn, es, Decimal("1.15"), lambda: t[0], lambda s: t.__setitem__(0, t[0] + s),
                                    lambda: left, budget=budget)
    return [h[2] for h in hit], t[0]


def test_polls_all_miners_until_one_has_a_cheap_offer():
    n = []

    def fn(m, h):
        n.append(m)
        return [_row(8.6)] if m == A else [_row(8.6), _row(1)] if n.count(B) >= 3 else []
    assert _wait(fn) == (["b"], 8.0)
    assert _wait(lambda m, h: [_row(1)]) == (["a", "b"], 0.0)


def test_wait_is_bounded_and_survives_errors():
    def bad(m, h):
        raise RuntimeError
    assert _wait(bad, budget=30) == ([], 28.0)
    assert _wait(lambda m, h: [], left=600) == ([], 0.0)


def _step(monkeypatch, cap, state, fn=lambda m, h: [_row(1)] if m == B else []):
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", cap)
    monkeypatch.setenv("FLOP_DIRECT_MINERS", f"{A} https://a q {HX}; {B} https://b q {HX}")
    monkeypatch.delenv("FLOP_DIRECT_PREFER_MINERS", raising=False)
    ns = _ns()
    ns["_fork_rule_ok"] = lambda m: True
    seen = []
    ns["_fork_offer_wrap"](lambda st, **k: seen.append((os.environ["FLOP_DIRECT_MINERS"],
                                                        os.environ.get("FLOP_DIRECT_PREFER_MINERS"))))(state, offers_fn=fn, now=1000)
    assert "https://a" in os.environ["FLOP_DIRECT_MINERS"] and "FLOP_DIRECT_PREFER_MINERS" not in os.environ
    return seen[0]


def test_only_miners_with_an_offer_go_to_the_core_and_their_hold_is_released(monkeypatch):
    ms = {fd._mkey(A): {"wait_until": 9999, "wait_why": "no offer"}, fd._mkey(B): {"wait_until": 9999, "wait_why": "no offer"}}
    assert _step(monkeypatch, "1.15", {fd.KEY: {"miners": ms}}) == (f"{B} https://b q {HX}", B)
    assert ms[fd._mkey(B)] == {} and ms[fd._mkey(A)]["wait_until"] == 9999


def test_other_holds_are_kept(monkeypatch):
    ms = {fd._mkey(B): {"wait_until": 9999, "wait_why": "not ready"}}
    got = _step(monkeypatch, "1.15", {fd.KEY: {"miners": ms}}, lambda m, h: [_row(1)])
    assert got == (f"{A} https://a q {HX}", A)            # B dang nghi: khong tinh la co offer
    assert ms[fd._mkey(B)]["wait_until"] == 9999


def test_no_wait_when_wallet_is_short_or_resting(monkeypatch):
    def boom(m, h):
        raise AssertionError
    assert "https://a" in _step(monkeypatch, "0.1", {}, boom)[0]
    assert "https://a" in _step(monkeypatch, "1.15", {fd.KEY: {"wait_until": 5000}}, boom)[0]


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


def test_miner_failing_the_rule_does_not_end_the_wait():
    es, t = [(A, HX, "a"), (B, HX, "b")], [0.0]
    hit = _ns()["_fork_wait_offer"](lambda m, h: [_row(1)], es, Decimal("1.15"), lambda: t[0],
                                    lambda s: t.__setitem__(0, t[0] + s), lambda: 9e9, ok=lambda m: m == B)
    assert [h[2] for h in hit] == ["b"]


def _hunt(monkeypatch, results, left=9000, spend=False, step=20, host="b"):
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "1.15")
    monkeypatch.setenv("FLOP_DIRECT_MINERS", f"{B} https://{host} q {HX}")
    ns, t, calls = _ns(), [1000.0], []
    ns["_fork_rule_ok"] = lambda m: True

    def core(st, **k):
        calls.append(k["now"])
        t[0] += step
        if spend:
            st[fd.KEY] = {"last_attempt": k["now"]}
        return dict(results[min(len(calls), len(results)) - 1])
    r = ns["_fork_offer_wrap"](core, sleep=lambda s: t.__setitem__(0, t[0] + s))(
        {}, offers_fn=lambda m, h: [_row(1)], now=1000, clock=lambda: t[0], deadline=1000 + left)
    return r["outcome"], calls


def test_a_missed_offer_is_hunted_again_in_the_same_run(monkeypatch):
    got, calls = _hunt(monkeypatch, [{"outcome": "backoff"}, {"outcome": "no_offer"}, {"outcome": "opened", "opened": 1}])
    assert got == "opened" and calls == [1000, 1025, 1050]


def test_hunt_stops_on_spend_booking_other_outcomes_and_time(monkeypatch):
    miss = [{"outcome": "backoff"}]
    assert len(_hunt(monkeypatch, miss, spend=True)[1]) == 1
    assert len(_hunt(monkeypatch, [{"outcome": "backoff", "booked": 1}])[1]) == 1
    for o in ("low_balance", "fee_wait", "fail_breaker", "unknown_outcome", "rpc_down"):
        assert len(_hunt(monkeypatch, [{"outcome": o}])[1]) == 1
    assert len(_hunt(monkeypatch, miss, left=2900)[1]) == 1
    assert 30 <= len(_hunt(monkeypatch, miss)[1]) <= 40        # het 15 phut thi dung


def _paced(monkeypatch, urls, result=None, **env):
    """Loi gia: lan 1 cho nhom boarders, lan 2 mo kenh."""
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "1.15")
    monkeypatch.setenv("FLOP_DIRECT_AUTO_MINERS", "on")
    monkeypatch.setenv("FLOP_DIRECT_MINERS", f"{A} https://{urls[0]} q {HX}; {B} https://{urls[1]} q {HX}")
    monkeypatch.delenv("FLOP_DIRECT_PREFER_MINERS", raising=False)
    monkeypatch.delenv("FORK_BOARDERS_WAIT", raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    ns, seen = _ns(), []
    ns["_fork_rule_ok"] = lambda m: True

    def core(st, **k):
        seen.append((os.environ["FLOP_DIRECT_MINERS"], os.environ["FLOP_DIRECT_AUTO_MINERS"]))
        return (result or {"outcome": "paced", "detail": "cho nhom miner boarders"}) if len(seen) == 1 else {"outcome": "opened"}
    r = ns["_fork_offer_wrap"](core)({}, offers_fn=lambda m, h: [_row(1)], now=1000)
    assert os.environ["FLOP_DIRECT_AUTO_MINERS"] == "on" and urls[0] in os.environ["FLOP_DIRECT_MINERS"]
    assert "FLOP_DIRECT_PREFER_MINERS" not in os.environ
    return r["outcome"], seen


def test_boarders_wait_falls_through_to_other_miners_with_an_offer(monkeypatch):
    out, seen = _paced(monkeypatch, ("a.boarders.com.br", "b.x"))
    assert out == "opened" and seen[1] == (f"{B} https://b.x q {HX}", "off")


def test_boarders_wait_keeps_hunting_in_the_same_run(monkeypatch):
    """28/12 01:55Z: chi miner nhom boarders co offer, loi tra paced -> luot dung sau 6 phut."""
    monkeypatch.delenv("FORK_BOARDERS_WAIT", raising=False)
    wait = {"outcome": "paced", "detail": "cho nhom miner boarders"}
    r, n = _hunt(monkeypatch, [wait, wait, {"outcome": "opened"}], host="a.boarders.com.br")[:2]
    assert len(n) == 3 and "opened" in str(r)
    assert len(_hunt(monkeypatch, [wait, {"outcome": "opened"}], left=2000, host="a.boarders.com.br")[1]) == 1
    assert len(_hunt(monkeypatch, [{"outcome": "paced", "detail": "daily pace"}, {"outcome": "opened"}], host="a.boarders.com.br")[1]) == 1


def test_boarders_wait_is_kept_when_switched_on_or_already_opened(monkeypatch):
    assert len(_paced(monkeypatch, ("a.boarders.com.br", "b.x"), FORK_BOARDERS_WAIT="on")[1]) == 1
    for r in ({"outcome": "paced", "detail": "daily pace"}, {"outcome": "paced", "detail": "boarders", "opened": 1},
              {"outcome": "opened", "detail": "boarders"}):
        assert len(_paced(monkeypatch, ("a.boarders.com.br", "b.x"), r)[1]) == 1


def test_retry_in_the_same_run_drops_the_no_offer_hold_and_asks_only_hits(monkeypatch):
    """28/12 02:02Z: lan goi dau ghi "nghi vi khong co offer", lan thu lai lien bi chinh lan nghi do chan -> backoff."""
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "1.15")
    monkeypatch.setenv("FLOP_DIRECT_AUTO_MINERS", "on")
    monkeypatch.setenv("FLOP_DIRECT_MINERS", f"{A} https://a.boarders.com.br q {HX}; {B} https://b.x q {HX}")
    monkeypatch.delenv("FORK_BOARDERS_WAIT", raising=False)
    ns, auto = _ns(), []
    ns["_fork_rule_ok"] = lambda m: True

    def core(st, **k):
        auto.append(os.environ["FLOP_DIRECT_AUTO_MINERS"])
        ms = st.setdefault(fd.KEY, {}).setdefault("miners", {})
        if (ms.get(fd._mkey(B)) or {}).get("wait_until"):
            return {"outcome": "backoff"}
        if len(auto) == 1:
            ms[fd._mkey(B)] = {"wait_until": 9e9, "wait_why": "no offer"}
            return {"outcome": "paced", "detail": "cho nhom miner boarders"}
        return {"outcome": "opened"}
    r = ns["_fork_offer_wrap"](core)({}, offers_fn=lambda m, h: [_row(1)], now=1000)
    assert r["outcome"] == "opened" and auto == ["off", "off"]


def _lost(monkeypatch, fee=False, why="open expired in the pool"):
    """Loi gia: lan 1 gui lenh mo o A nhung bi gianh; lan 2 mo duoc o B."""
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "1.15")
    monkeypatch.setenv("FLOP_DIRECT_MINERS", f"{A} https://a.x q {HX}; {B} https://b.x q {HX}")
    ns, t, seen = _ns(), [1000.0], []
    ns["_fork_rule_ok"] = lambda m: True

    def core(st, **k):
        seen.append(os.environ["FLOP_DIRECT_MINERS"])
        t[0] += 60
        if len(seen) > 1:
            return {"outcome": "opened", "opened": 1}
        g = st.setdefault(fd.KEY, {})
        g["last_attempt"] = k["now"]
        g.setdefault("miners", {})[fd._mkey(A)] = {"wait_until": k["now"] + 360, "wait_why": why}
        if fee:
            fd.breaker_fail(g, A, "0x34", k["now"])
        return {"outcome": "backoff"}
    r = ns["_fork_offer_wrap"](core, sleep=lambda s: t.__setitem__(0, t[0] + s))(
        {}, offers_fn=lambda m, h: [_row(1)], now=1000, clock=lambda: t[0], deadline=10000)
    return r["outcome"], seen


def test_an_open_lost_in_the_pool_without_a_fee_keeps_hunting_other_miners(monkeypatch):
    """29/12 12:25-13:31Z: moi luot chi thu 1 lenh mo roi nghi, du lenh tu huy khong mat phi."""
    out, seen = _lost(monkeypatch)
    assert out == "opened" and len(seen) == 2 and A not in seen[1] and B in seen[1]


def test_a_failed_open_that_may_cost_a_fee_still_ends_the_run(monkeypatch):
    assert len(_lost(monkeypatch, fee=True)[1]) == 1
    assert len(_lost(monkeypatch, why="session failed")[1]) == 1


def _long(v, blocks):
    r = _row(v)
    r["offer"].update(maxDuration=str(blocks), maxTurns=1024)
    return r


def test_offer_locked_too_long_for_a_slow_miner_does_not_end_the_wait(monkeypatch):
    """30/12: 5Dc82XCn chi co offer khoa 3600 khoi, loi luon tu choi -> vong hoi phai cho miner khac."""
    import fork_strict
    monkeypatch.setenv("FLOP_DIRECT_FAST_TURNS", "long30")
    monkeypatch.setitem(fork_strict.PACE, A, 9452)
    n = []

    def fn(m, h):
        n.append(m)
        return [_long(1, 3600)] if m == A else [_long(1, 1200)] if n.count(B) >= 3 else []
    assert _wait(fn) == (["b"], 8.0)
    assert _wait(lambda m, h: [_long(1, 3600), _long(1, 1200)] if m == A else []) == (["a"], 0.0)
    assert _wait(lambda m, h: [_long(1, 3600), _long(8, 1200)] if m == A else [], budget=10)[0] == []


def test_long_offer_still_counts_when_the_miner_can_run_a_long_session(monkeypatch):
    import fork_strict
    monkeypatch.setenv("FLOP_DIRECT_FAST_TURNS", "long30")
    monkeypatch.setitem(fork_strict.PACE, A, 35000)         # loi tu chon 30 luot
    assert _wait(lambda m, h: [_long(1, 2400)] if m == A else [])[0] == ["a"]
    monkeypatch.setitem(fork_strict.PACE, A, 0)             # chua do duoc toc do: khong loai
    assert _wait(lambda m, h: [_long(1, 2400)] if m == A else [])[0] == ["a"]
    monkeypatch.setitem(fork_strict.PACE, A, 23000)         # miner nhom: so luot do fork dat
    monkeypatch.setenv("FLOP_DIRECT_TIMEOUT_SEC", "3650")
    monkeypatch.setattr(fork_long_group, "members", lambda *a: [A])
    assert _wait(lambda m, h: [_long(1, 2400)] if m == A else [])[0] == ["a"]


FREE = ("[direct] phiên với miner {}… thất bại (mã 1): open_expired: the opening transaction expired in the pool before reaching a block; "
        "no fee was charged — no channel was opened")


def _taken(monkeypatch, lines):
    """Loi gia: hai lan dau bao offer_taken kem cac dong log `lines`, lan ba mo duoc. Tra (ket qua, so lan goi, lan nghi cua A con lai)."""
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "1.15")
    monkeypatch.setenv("FLOP_DIRECT_MINERS", f"{A} https://a.x q {HX}")
    ns, t, held, out = _ns(), [1000.0], [], []
    ns["_fork_rule_ok"] = lambda m: True

    def core(st, **k):
        g = st.setdefault(fd.KEY, {})
        held.append((g.get("miners") or {}).get(fd._mkey(A), {}).get("wait_until"))
        t[0] += 40
        if len(held) > 2:
            return {"outcome": "opened", "opened": 1}
        g["last_attempt"] = k["now"]
        g.setdefault("miners", {})[fd._mkey(A)] = {"wait_until": k["now"] + 300, "wait_why": "open_expired"}
        for x in lines:
            k["log"](x.format(A[:8]))
        return {"outcome": "offer_taken", "detail": "hết hạn trước khi lệnh mở vào khối" if lines == [FREE] else ""}
    r = ns["_fork_offer_wrap"](core, sleep=lambda s: t.__setitem__(0, t[0] + s))(
        {}, offers_fn=lambda m, h: [_row(1)], now=1000, clock=lambda: t[0], deadline=10000, log=out.append)
    return r["outcome"], held, out


def test_offer_taken_after_a_free_expiry_retries_the_same_miner_at_once(monkeypatch):
    """30/12 12:20-12:43Z: 4 luot lien dung sau MOT lenh het han vi ket qua ten moi "offer_taken"; ~37% lenh mo vao khoi."""
    out, held, said = _taken(monkeypatch, [FREE])
    assert out == "opened" and held == [None, None, None] and len(said) == 2


def test_offer_taken_that_may_cost_a_fee_ends_the_run(monkeypatch):
    paid = "[direct] phiên với miner {}… thất bại (mã 1): 0x34 offer already used"
    assert len(_taken(monkeypatch, [paid])[1]) == 1
    assert len(_taken(monkeypatch, [FREE, paid])[1]) == 1       # mot lenh mien phi khong che duoc lenh mat phi
    assert len(_taken(monkeypatch, [])[1]) == 1                 # khong ro -> dung nhu cu
