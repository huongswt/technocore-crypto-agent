"""28/12 chu vi: nhom miner nhieu luot duoc mo truoc, so luot theo suc miner; khong mo duoc -> chay nhu cu."""
import os
from decimal import Decimal

import fork_long_group as g
import fork_pick_miners as p
import fork_strict as fs
import flop_direct as fd
from test_fork_offer_wait import A, B, HX, _ns


def _row(v=1, lock=2400):
    return {"offer": {"minEscrow": str(int(Decimal(str(v)) * 10 ** 18)), "maxDuration": lock, "maxTurns": 1024}}


def test_group_file_is_in_the_pool():
    pool = {l.split()[0] for l in open("fork_miner_pool.txt", encoding="utf-8") if l.startswith("5")}
    assert len(g.members()) == 60 and set(g.members()) <= pool
    assert g.members("khong-co.txt") == []


def test_turns_follow_miner_speed_and_lock():
    assert g.turns_for(40000, 2400, 3650, 30) == 30
    assert g.turns_for(12000, 14400, 3650, 30) < g.MIN_TURNS           # cho 3650 s khong kip 12 luot
    assert g.turns_for(40000, 1200, 3650, 30) == 21
    assert g.turns_for(0, 2400, 3650, 30) == 0 and g.turns_for(40000, 300, 3650, 30) == 0


def test_lock_ignores_offers_above_the_cap():
    assert g.lock_of([_row(2, 1200), _row(1, 2400), {}], Decimal("1.15")) == 2400


def test_accepted_steps_down_to_what_the_core_takes(monkeypatch):
    monkeypatch.setenv("FLOP_DIRECT_TURNS", "8")

    def config():
        n = int(os.environ["FLOP_DIRECT_TURNS"])
        return {"turns": n}, ["x"] + (["qua tran"] if n > 16 else [])
    assert g.accepted(30, config) == (16, {"turns": 16}) and os.environ["FLOP_DIRECT_TURNS"] == "8"


def _go(monkeypatch, outcomes, caps=None, group=(B,)):
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "1.15")
    monkeypatch.setenv("FLOP_DIRECT_TIMEOUT_SEC", "3650")
    monkeypatch.setenv("FLOP_DIRECT_TURNS", "8")
    monkeypatch.setenv("FLOP_DIRECT_AUTO_MINERS", "on")
    monkeypatch.setenv("FLOP_DIRECT_MINERS", f"{A} https://a q {HX}; {B} https://b q {HX}")
    monkeypatch.setattr(g, "members", lambda path=None: list(group))
    monkeypatch.setattr(fs, "PACE", {A: 40000, B: 40000} if caps is None else caps)
    ns, seen = _ns(), []
    ns["_fork_rule_ok"] = lambda m: True

    def core(st, **k):
        seen.append((os.environ["FLOP_DIRECT_MINERS"].count("https"), os.environ["FLOP_DIRECT_TURNS"], os.environ["FLOP_DIRECT_AUTO_MINERS"]))
        o = outcomes[min(len(seen), len(outcomes)) - 1]
        if o == "error":
            st[fd.KEY] = {"last_attempt": 5}
        return {"outcome": o}
    r = ns["_fork_offer_wrap"](core)({}, offers_fn=lambda m, h: [_row()], now=1000, clock=lambda: 1000.0, deadline=3000.0)
    assert os.environ["FLOP_DIRECT_TURNS"] == "8" and os.environ["FLOP_DIRECT_AUTO_MINERS"] == "on"
    return r["outcome"], seen


def test_group_goes_first_with_many_turns(monkeypatch):
    assert _go(monkeypatch, ["opened"]) == ("opened", [(1, "30", "off")])


def test_nothing_opened_runs_as_before(monkeypatch):
    for miss in ("backoff", "paced"):
        assert _go(monkeypatch, [miss, "opened"]) == ("opened", [(1, "30", "off"), (2, "8", "off")])


def test_a_failed_open_is_not_followed_by_a_second_call(monkeypatch):
    assert _go(monkeypatch, ["error", "opened"]) == ("error", [(1, "30", "off")])


def test_slow_unknown_or_other_miners_keep_eight_turns(monkeypatch):
    for kw in ({"caps": {B: 9000}}, {"caps": {}}, {"group": ()}):
        assert _go(monkeypatch, ["opened"], **kw) == ("opened", [(2, "8", "off")])


def test_rule_check_remembers_the_real_pace(monkeypatch):
    def ch(gn, n, st="PAID"):
        return {"miner": "m", "capGflopsPerSec": 18000, "aggregateGn": str(gn), "openedBlock": 100, "statusBlockNumber": 100 + n,
                "paymentStatus": st}
    monkeypatch.setattr(fs, "PACE", {})
    slow = [ch(33_000_000, 5500)] * 3
    fs.size_reason(slow + [ch(2_000_000, 100), ch(40_000_000, 10, "LOCKED"), {"miner": "m"}])
    assert fs.PACE == {"m": 6000} and g.turns_for(6000, 14400, 3650, 30) < g.MIN_TURNS
    fs.size_reason([ch(33_000_000, 1000)] * 3)
    assert fs.PACE == {"m": 18000}                    # khong bao gio vuot cap
    assert fs.pace_of(slow[:2]) == 0


def test_picker_puts_the_group_first_among_fast_miners(monkeypatch):
    monkeypatch.setattr(p, "GROUP", {"b", "s"})
    monkeypatch.setattr(p, "CAP", {"a": 20000, "b": 20000, "s": 9500})
    got = [(0.9, 0, f"{x} https://{x} qwen/qwen3-14b 0x0") for x in ("s", "a", "b")]
    assert [x[2][0] for x in sorted(got, key=lambda x: p.order_key(x, {}))] == ["b", "a", "s"]
