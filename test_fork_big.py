"""31/12 chu vi "Cho coc 20": phien coc 20 FLOP chi voi hai miner deepseek, mot phien roi dung."""
import os
from decimal import Decimal

import fork_big as b
import fork_strict as fs
import flop_direct as fd
from test_fork_offer_wait import A, HX, _ns

M1, M2 = b.MINERS


def _row(v=20, lock=2400, turns=140):
    return {"offer": {"minEscrow": str(int(Decimal(str(v)) * 10 ** 18)), "maxDuration": str(lock), "maxTurns": turns}}


def _run(monkeypatch, room="21", used=0, outcomes=("opened",), offers=None, since=None, bad="", limit="1", raises=False):
    for k, v in {"MAX_FLOP": "1.5", "ESCROW_CAP": "1.6", "TIMEOUT_SEC": "4500", "TURNS": "8", "AUTO_MINERS": "on",
                 "MINERS": f"{A} https://a q {HX}"}.items():
        monkeypatch.setenv("FLOP_DIRECT_" + k, v)
    for k in ("MAX_OVERPAY", "MAX_DURATION_SEC", "PREFER_MINERS"):
        monkeypatch.delenv("FLOP_DIRECT_" + k, raising=False)
    monkeypatch.setenv("FORK_ESCROW_LONG", "4")
    monkeypatch.setenv("FORK_ESCROW_BIG", "20")
    monkeypatch.setenv("FORK_BIG_LIMIT", limit)
    monkeypatch.setenv("FORK_LONG_ROOM", room)
    monkeypatch.setattr(b, "used", lambda *a: used)
    monkeypatch.setattr(b.phase, "__defaults__", (lambda: used,))
    monkeypatch.setitem(b._since, "at", since)
    monkeypatch.setattr(fs, "long_allowed", lambda: True)
    monkeypatch.setattr(fs, "reason", lambda m, turns=None: bad if m in b.MINERS else "")
    monkeypatch.setattr(fs, "PACE", {A: 40000})
    import fork_chain_check as cc
    monkeypatch.setattr(cc, "usable", lambda m, rows, **k: rows)
    ns, got, t, st = _ns(), [], [1000.0], {}

    def core(s, **k):
        e = os.environ
        got.append((e["FLOP_DIRECT_MINERS"].split()[0], e["FLOP_DIRECT_TURNS"], e["FLOP_DIRECT_MAX_FLOP"], e["FLOP_DIRECT_ESCROW_CAP"],
                    e.get("FLOP_DIRECT_MAX_DURATION_SEC"), e.get("FORK_ONE"), k["deadline"]))
        if raises:
            s[fd.KEY] = {"last_attempt": 5}
            raise RuntimeError("x")
        return {"outcome": outcomes[min(len(got), len(outcomes)) - 1]}
    rows = {M1: [_row()], M2: [_row()], A: [_row(1)]} if offers is None else offers
    r = ns["_fork_offer_wrap"](core, sleep=lambda s: t.__setitem__(0, t[0] + s))(
        st, offers_fn=lambda m, h: rows.get(m, []), now=1000, clock=lambda: t[0], deadline=8200.0)
    e = os.environ
    assert (e["FLOP_DIRECT_MAX_FLOP"], e["FLOP_DIRECT_ESCROW_CAP"], e["FLOP_DIRECT_TURNS"]) == ("1.5", "1.6", "8")
    assert "FORK_ONE" not in e and "FLOP_DIRECT_MAX_DURATION_SEC" not in e
    return r, got, st


def test_big_session_opens_alone_with_its_own_limits(monkeypatch):
    r, got, _ = _run(monkeypatch)
    assert r["outcome"] == "opened" and got == [(M1, "140", "20", "20", "2400", "1", 8200.0 + b.EXTRA_SEC)]


def test_small_wallet_or_used_up_runs_as_before(monkeypatch):
    for kw in ({"room": "19.9"}, {"used": 1}):
        got = _run(monkeypatch, **kw)[1]
        assert got and got[0][0] == A and got[0][2] == "1.5" and got[0][6] == 8200.0, kw


NO_BIG = {A: [_row(1)]}


def test_miners_below_the_rule_never_hold_the_money(monkeypatch):
    """31/12 13:33-19:40: hai miner 66-76% PAID, vi 26.5 FLOP nam yen 6 gio."""
    r, got, _ = _run(monkeypatch, bad="PAID 70%")
    assert r["outcome"] == "opened" and len(got) == 1 and got[0][0] == A and got[0][2] == "1.5"


def test_no_wait_by_default_and_a_hold_always_ends(monkeypatch):
    for kw in ({"offers": NO_BIG}, {"used": None}, {"offers": {M1: [_row(20.5)], M2: [_row(20, lock=1200)], **NO_BIG}}):
        r, got, _ = _run(monkeypatch, **kw)        # khong co offer lon: mo phien thuong ngay
        assert r["outcome"] == "opened" and [x[0] for x in got] == [A], kw
    monkeypatch.setattr(b, "HOLD", 300)
    seen = []
    ns_hold = b.holding
    monkeypatch.setattr(b, "holding", lambda now: seen.append(now) or ns_hold(now))
    r, got, _ = _run(monkeypatch, offers=NO_BIG, since=None)                 # moi luot chay deu tu het cho sau HOLD giay
    assert r["outcome"] == "opened" and [x[0] for x in got] == [A]
    assert seen[0] == 1000.0 and b.HOLD <= seen[-1] - 1000.0 <= b.HOLD + 30


def test_turns_step_down_and_second_miner_is_tried(monkeypatch):
    got = _run(monkeypatch, outcomes=("run_budget", "run_budget", "no_offer", "opened"))[1]
    assert [(x[0], x[1]) for x in got] == [(M1, "140"), (M1, "120"), (M1, "100"), (M2, "140")]


def test_error_after_an_open_never_falls_back_to_another_session(monkeypatch):
    import pytest
    seen = []
    with pytest.raises(RuntimeError):
        seen.append(_run(monkeypatch, raises=True))
    assert not seen


def test_count_and_model_exception():
    rows = [{"miner": M1, "escrow": str(20 * 10 ** 18)}, {"miner": M2, "escrow": str(10 ** 18)}, {"miner": A, "escrow": str(20 * 10 ** 18)}]
    assert b.count(rows) == 1
    ok = [{"miner": M1, "modelHash": b.MODEL}]
    assert fs.size_reason(ok) == "" and "model khong phai" in fs.size_reason([{"miner": A, "modelHash": b.MODEL}])
    assert "model khong phai" in fs.size_reason([{"miner": M1, "modelHash": "0xabc"}])


def test_unreadable_explorer_means_unknown():
    class Req:
        @staticmethod
        def get(*a, **k):
            raise ValueError
    b._used.update(at=0.0, n=None)
    assert b.used(req=Req.get, sleep=lambda s: None) is None


def test_workflow_carries_the_settings():
    y = open(".github/workflows/agent_cron.yml", encoding="utf-8").read()
    assert "vars.FORK_ESCROW_BIG || '20'" in y and "vars.FORK_BIG_LIMIT || '1'" in y and "timeout-minutes: 345" in y
    assert 345 * 60 >= 7200 + b.EXTRA_SEC + 900


def test_cheaper_big_session_still_counts_toward_the_limit():
    """31/12: gia ha con 14 FLOP; moc 15 cu bo sot phien nay nen FORK_BIG_LIMIT=1 khong chan duoc phien thu hai."""
    for v in (14, 10, 20):
        assert b.count([{"miner": M1, "escrow": str(v * 10 ** 18)}, {"miner": A, "escrow": str(v * 10 ** 18)}]) == 1
