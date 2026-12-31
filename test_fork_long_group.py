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
    assert g.turns_for(24500, 2400, 3650, 30) < 24 and g.turns_for(24500, 2400, 4500, 30) == 30
    assert g.turns_for(0, 2400, 3650, 30) == 0 and g.turns_for(40000, 300, 3650, 30) == 0


def test_lock_ignores_offers_above_the_cap():
    assert g.lock_of([_row(2, 1200), _row(1, 2400), {}], Decimal("1.15")) == 2400


def test_accepted_steps_down_to_what_the_core_takes(monkeypatch):
    monkeypatch.setenv("FLOP_DIRECT_TURNS", "8")

    def config():
        n = int(os.environ["FLOP_DIRECT_TURNS"])
        return {"turns": n}, ["x"] + (["qua tran"] if n > 16 else [])
    assert g.accepted(30, config) == (16, {"turns": 16}) and os.environ["FLOP_DIRECT_TURNS"] == "8"


def _go(monkeypatch, outcomes, caps=None, group=(B,), allowed=False, deadline=3000.0, lock=2400):
    monkeypatch.setattr(fs, "long_allowed", lambda: allowed)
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
    r = ns["_fork_offer_wrap"](core)({}, offers_fn=lambda m, h: [_row(lock=lock)], now=1000, clock=lambda: 1000.0, deadline=deadline)
    assert os.environ["FLOP_DIRECT_TURNS"] == "8" and os.environ["FLOP_DIRECT_AUTO_MINERS"] == "on"
    return r["outcome"], seen


def test_group_goes_first_with_many_turns(monkeypatch):
    assert _go(monkeypatch, ["opened"]) == ("opened", [(1, "16", "off")])


def test_nothing_opened_runs_as_before(monkeypatch):
    for miss in ("backoff", "paced"):
        assert _go(monkeypatch, [miss, "opened"]) == ("opened", [(1, "16", "off"), (1, "8", "off")])      # miner nhom vua truot khong bi mo 8 luot


def test_a_failed_open_is_not_followed_by_a_second_call(monkeypatch):
    assert _go(monkeypatch, ["error", "opened"]) == ("error", [(1, "16", "off")])


def test_slow_unknown_or_other_miners_keep_eight_turns(monkeypatch):
    for kw in ({"caps": {B: 9000}}, {"caps": {}}, {"group": ()}):
        assert _go(monkeypatch, ["opened"], **kw, lock=1200) == ("opened", [(2, "8", "off")])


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


def _hist(paid, n=50, gn=30_000_000, blocks=1000, miner=B):
    """50 kenh hoan tat, kenh hong nam ngoai 10 kenh moi nhat."""
    import time
    now = time.time() * 1000
    return [{"miner": miner, "agent": "x", "modelHash": fs.MODEL_14B, "capGflopsPerSec": 40000, "aggregateGn": str(gn),
             "openedBlock": 1, "statusBlockNumber": 1 + blocks, "openedAt": now - (i + 1) * 6e4, "updatedAt": now - i * 6e4,
             "status": "settled", "paymentStatus": "PAID" if i < paid else "REFUNDED"} for i in range(n)]


def _rule(monkeypatch, rows, group=(B,), ok=True):
    monkeypatch.setattr(g, "members", lambda path=None: list(group))
    monkeypatch.setattr(fs, "fetch", lambda m, **k: rows)
    monkeypatch.setattr(fs, "own_open_fails", lambda *a, **k: {})
    monkeypatch.setattr(fs, "own_bad_channels", lambda *a, **k: set())
    monkeypatch.setitem(fs._chan, "group_ok", ok)
    monkeypatch.setattr(fs, "PACE", {})
    fs._cache.clear()


def test_seventy_percent_only_for_the_group_and_only_for_long_sessions(monkeypatch):
    _rule(monkeypatch, _hist(36))                                  # 72%
    monkeypatch.setenv("FLOP_DIRECT_TURNS", "8")
    assert "72% < 80%" in fs.reason(B) and fs.reason(B, turns=12) == "" and "72%" in fs.reason(B)
    monkeypatch.setenv("FLOP_DIRECT_TURNS", "20")
    assert fs.reason(B) == "" and "72%" in fs.reason(A)            # A ngoai nhom
    _rule(monkeypatch, _hist(34))
    assert "68% < 70%" in fs.reason(B)
    _rule(monkeypatch, _hist(36), ok=False)                        # nhom tra kem voi vi nay -> ve 80%
    assert "72% < 80%" in fs.reason(B)
    fs._cache.clear()


def test_relaxed_miner_opens_long_or_not_at_all(monkeypatch):
    for lock, want in ((2400, [("26", "off")]), (600, [])):
        _rule(monkeypatch, _hist(36))
        for k, v in {"MAX_FLOP": "1.15", "TIMEOUT_SEC": "3650", "TURNS": "8", "AUTO_MINERS": "on", "MINERS": f"{B} https://b q {HX}"}.items():
            monkeypatch.setenv("FLOP_DIRECT_" + k, v)
        ns, opened, t = _ns(), [], [1000.0]

        def core(st, **k):
            if fs.reason(B):
                return {"outcome": "fork_strict"}
            opened.append((os.environ["FLOP_DIRECT_TURNS"], os.environ["FLOP_DIRECT_AUTO_MINERS"]))
            return {"outcome": "opened", "opened": 1}
        ns["_fork_offer_wrap"](core, sleep=lambda s: t.__setitem__(0, t[0] + s))(
            {}, offers_fn=lambda m, h: [_row(1, lock)], now=1000, clock=lambda: t[0], deadline=5000.0)
        assert opened == want
    fs._cache.clear()


def test_group_trial_ends_after_ten_bad_channels():
    now = fs.GROUP_SINCE_MS + 10 ** 9

    def ch(st, at=fs.GROUP_SINCE_MS + 1, m=B):
        return {"miner": m, "paymentStatus": st, "status": "settled", "openedAt": at}
    bad = [ch("PAID")] * 4 + [ch("REFUNDED")] * 6
    assert not fs.group_ok(bad, {B}, now)
    assert fs.group_ok(bad[1:], {B}, now) and fs.group_ok([ch("PAID")] * 5 + [ch("REFUNDED")] * 5, {B}, now)
    assert fs.group_ok([dict(r, openedAt=1) for r in bad], {B}, now) and fs.group_ok(bad, {A}, now)


def test_picker_keeps_fast_group_miner_at_seventy(monkeypatch):
    monkeypatch.setattr(p, "GROUP", {B})
    _rule(monkeypatch, [])
    assert p.long_ok(B, _hist(36)) and not p.long_ok(A, _hist(36))
    assert not p.long_ok(B, _hist(36, blocks=6000))                # cham: khong kip 12 luot


def test_group_miner_missing_from_the_list_is_still_asked(monkeypatch):
    """28/12 04:40Z: miner nhom dat luat sau khi danh sach da chot van duoc hoi offer va mo."""
    _rule(monkeypatch, _hist(36))
    monkeypatch.setattr(g, "extra_entries", lambda have: [e for e in [(B, HX, f"{B} https://b q {HX}")] if B not in have])
    for k, v in {"MAX_FLOP": "1.15", "TIMEOUT_SEC": "3650", "TURNS": "8", "MINERS": f"{A} https://a q {HX}"}.items():
        monkeypatch.setenv("FLOP_DIRECT_" + k, v)
    ns, got = _ns(), []

    def core(st, **k):
        k["log"](f"[direct] mo miner {B[:8]}")
        got.append((os.environ["FLOP_DIRECT_MINERS"], os.environ["FLOP_DIRECT_TURNS"], fs.reason(B)))
        return {"outcome": "opened", "opened": 1}
    ns["_fork_offer_wrap"](core)({}, offers_fn=lambda m, h: [_row()] if m == B else [], now=1000, clock=lambda: 1000.0, deadline=5000.0)
    assert got == [(f"{B} https://b q {HX}", "26", "")] and os.environ["FLOP_DIRECT_MINERS"].startswith(A)
    fs._cache.clear()


def test_extra_entries_cover_the_whole_group_once():
    e = g.extra_entries(set())
    assert len(e) == len(g.turn_members()) and all(len(x[2].split()) == 4 and x[2].split()[1].startswith("https://") for x in e)
    assert len(g.extra_entries({e[0][0]})) == len(g.turn_members()) - 1


def test_plan_has_one_turn_count_every_miner_of_the_tier_can_finish():
    pace = {"a": 40000, "b": 33000, "c": 20500, "d": 17000, "e": 13500, "f": 9000}
    hits = [(m, HX, m) for m in "abcdefz"]
    kw = dict(group=set("abcdef"), most=30)
    got = g.plan(hits, lambda m, h: [_row()], Decimal("1.15"), 3650, lambda m: pace.get(m, 0), **kw)
    assert [("".join(h[0] for h in hs), n) for hs, n in got] == [("ab", 28), ("c", 18), ("d", 16), ("e", 13)]
    got = g.plan(hits, lambda m, h: [_row()], Decimal("1.15"), 3650, lambda m: pace.get(m, 0), group=set("abcdef"), most=g.SAFE)
    assert [("".join(h[0] for h in hs), n) for hs, n in got] == [("abcd", 16), ("e", 13)]


def test_thirty_turns_only_when_allowed_and_the_run_has_time(monkeypatch):
    assert _go(monkeypatch, ["opened"], allowed=True, deadline=7000.0)[1] == [(1, "30", "off")]
    assert _go(monkeypatch, ["opened"], allowed=True)[1] == [(1, "16", "off")]                 # luot sap het gio
    assert _go(monkeypatch, ["opened"], deadline=7000.0)[1] == [(1, "16", "off")]              # cau dao da ngat
    slow = {"caps": {A: 40000, B: 17000}, "group": (A, B), "allowed": True, "deadline": 7000.0}
    assert _go(monkeypatch, ["backoff", "opened"], **slow)[1] == [(1, "30", "off"), (1, "16", "off")]
    assert _go(monkeypatch, ["error", "opened"], **slow)[1] == [(1, "30", "off")]


def test_two_unpaid_channels_bring_back_sixteen_turns():
    now = fs.LONG_SINCE_MS + 10 ** 9

    def ch(st, at=fs.LONG_SINCE_MS + 1, m=B):
        return {"miner": m, "paymentStatus": st, "status": "settled", "openedAt": at}
    P, R = "PAID", "REFUNDED"
    for sts, want in (([], True), ([R], True), ([R, R], False), ([P, R, R], False), ([P, P, R, R], False), ([P, P, P, R, R], True)):
        assert fs.long_ok([ch(x) for x in sts], {B}, now) is want
    assert fs.long_ok([ch(R, 1)] * 3, {B}, now) and fs.long_ok([ch(R)] * 3, {A}, now)


class _Core:
    LONG_FIRST_MINERS = (A,)
    LONG_BACKUP_MINERS = {B: 1}


def test_core_picks_thirty_only_for_fast_miners_with_long_offers(monkeypatch):
    assert (g.need(A, _Core), g.need(B, _Core), g.need("5" + "C" * 47, _Core), g.need(A, object())) == (18000, 12000, 30000, 30000)
    monkeypatch.setenv("FLOP_DIRECT_FAST_TURNS", "long30")
    assert g.core_long(A, 30000, 1800) and not g.core_long(A, 29999, 2400) and not g.core_long(A, 40000, 1799)
    monkeypatch.setenv("FLOP_DIRECT_FAST_TURNS", "")
    assert not g.core_long(A, 40000, 2400)


def test_turns_are_set_even_when_the_core_could_choose(monkeypatch):
    """29/12 17:27: de loi tu chon thi 5HpfwAa7 (uu tien cua loi, toc do 23844) chi mo 8 luot."""
    monkeypatch.setenv("FLOP_DIRECT_FAST_TURNS", "long30")
    monkeypatch.delenv("FORK_CORE_LONG", raising=False)
    kw = {"allowed": True, "deadline": 9000.0}
    assert _go(monkeypatch, ["opened"], **kw)[1] == [(1, "30", "off")]
    assert "FORK_CORE_LONG" not in os.environ
    assert _go(monkeypatch, ["opened"], deadline=9000.0)[1] == [(1, "16", "off")]              # cau dao ngat: 16 luot
    assert _go(monkeypatch, ["opened"], caps={A: 40000, B: 29000}, **kw)[1] == [(1, "25", "off")]
    monkeypatch.setattr(g, "need", lambda m, core=None: 12000)
    assert _go(monkeypatch, ["opened"], caps={A: 40000, B: 23844}, **kw)[1] == [(1, "20", "off")]
    assert _go(monkeypatch, ["opened"], caps={A: 40000, B: 12000}, **kw)[1] == [(1, "8", "off")]   # tinh ra < 12 luot: loi tu chon


def test_core_choice_lets_seventy_percent_miners_in(monkeypatch):
    _rule(monkeypatch, _hist(36))
    monkeypatch.setenv("FLOP_DIRECT_TURNS", "8")
    assert "72% < 80%" in fs.reason(B)
    monkeypatch.setenv("FORK_CORE_LONG", "30")
    assert fs.reason(B) == ""
    fs._cache.clear()


def test_missed_long_miner_is_not_opened_with_eight_turns(monkeypatch):
    """28/12 15:13: 5H8u1EGE truot offer o lan goi 26 luot, lan goi thuong ngay sau mo chinh no voi 8 luot."""
    for k, v in {"MAX_FLOP": "1.15", "TIMEOUT_SEC": "3650", "TURNS": "8", "FAST_TURNS": "",
                 "MINERS": f"{A} https://a q {HX}; {B} https://b q {HX}"}.items():
        monkeypatch.setenv("FLOP_DIRECT_" + k, v)
    monkeypatch.setattr(g, "members", lambda path=None: [B])
    monkeypatch.setattr(fs, "PACE", {A: 40000, B: 29000})
    monkeypatch.setattr(fs, "long_allowed", lambda: True)
    ns, got = _ns(), []
    ns["_fork_rule_ok"] = lambda m: True

    def core(st, **k):
        got.append((os.environ["FLOP_DIRECT_MINERS"], os.environ["FLOP_DIRECT_TURNS"]))
        return {"outcome": "backoff" if len(got) == 1 else "opened"}
    ns["_fork_offer_wrap"](core)({}, offers_fn=lambda m, h: [_row()], now=1000, clock=lambda: 1000.0, deadline=9000.0)
    assert got == [(f"{B} https://b q {HX}", "25"), (f"{A} https://a q {HX}", "8")]


def test_turns_used_are_read_from_the_core_log():
    assert g.chosen(["x", "mở phiên NHIỀU LƯỢT qua LongSession của SDK (30 lượt tối đa, kiểm endpoint"]) == 30
    assert g.chosen(["no_offer"]) is None and g.chosen([]) is None


def test_no_turn_cap_is_forced_on_the_core():
    src = open("fork_patch.py", encoding="utf-8").read() + open("fork_long_group.py", encoding="utf-8").read()
    yml = open(".github/workflows/agent_cron.yml", encoding="utf-8").read()
    assert "uncapped" not in src
    assert "vars.FORK_TURNS || '8'" in yml and "vars.FLOP_DIRECT_FAST_TURNS || 'long30'" in yml and "vars.FORK_RUN_BUDGET_SEC || '7200'" in yml


WAITS = []


def _dear(monkeypatch, room="8", price=3, pace=40000, outcomes=("opened",), members=(B,), allowed=True, deadline=9000.0, extra=()):
    """30/12 chu vi 'cho coc len 4': A (ngoai nhom) va B deu chao `price` FLOP."""
    for k, v in {"MAX_FLOP": "1.5", "ESCROW_CAP": "1.6", "TIMEOUT_SEC": "4500", "TURNS": "8", "AUTO_MINERS": "on",
                 "MINERS": f"{A} https://a q {HX}; {B} https://b q {HX}"}.items():
        monkeypatch.setenv("FLOP_DIRECT_" + k, v)
    monkeypatch.delenv("FLOP_DIRECT_MAX_OVERPAY", raising=False)
    monkeypatch.setenv("FORK_ESCROW_LONG", "4")
    monkeypatch.setenv("FORK_LONG_ROOM", room)
    monkeypatch.setattr(g, "members", lambda path=None: list(members))
    monkeypatch.setattr(g, "turn_members", lambda: list(members) + list(extra))
    monkeypatch.setattr(g, "extra_entries", lambda have: [])
    monkeypatch.setattr(fs, "PACE", {A: 40000, B: pace})
    monkeypatch.setattr(fs, "long_allowed", lambda: allowed)
    monkeypatch.setattr(fs, "reason", lambda m, turns=None: "")
    ns, got, t = _ns(), [], [1000.0]
    ns["_fork_rule_ok"] = lambda m: True

    def core(st, **k):
        e = os.environ
        seen = [int(r["offer"]["minEscrow"]) // 10 ** 18 for r in k["offers_fn"](B, HX)]
        got.append((e["FLOP_DIRECT_MINERS"].count("https"), e["FLOP_DIRECT_TURNS"], e["FLOP_DIRECT_MAX_FLOP"], e["FLOP_DIRECT_ESCROW_CAP"],
                    e.get("FLOP_DIRECT_MAX_OVERPAY"), e.get("FORK_ONE"), seen))
        WAITS.append((e["FLOP_DIRECT_TIMEOUT_SEC"], k["deadline"]))
        return {"outcome": outcomes[min(len(got), len(outcomes)) - 1]}
    import fork_chain_check as cc
    monkeypatch.setattr(cc, "usable", lambda m, rows, **k: rows)
    r = ns["_fork_offer_wrap"](core, sleep=lambda s: t.__setitem__(0, t[0] + s))(
        {}, offers_fn=lambda m, h: [_row(price)], now=1000, clock=lambda: t[0], deadline=deadline)
    e = os.environ
    assert (e["FLOP_DIRECT_MAX_FLOP"], e["FLOP_DIRECT_ESCROW_CAP"], e["FLOP_DIRECT_TURNS"]) == ("1.5", "1.6", "8")
    assert "FORK_ONE" not in e and "FLOP_DIRECT_MAX_OVERPAY" not in e
    return r, got


def test_three_flop_offer_opens_one_long_channel(monkeypatch):
    assert _dear(monkeypatch)[1] == [(1, "39", "4", "4", "0", "1", [3])]


def test_extra_miners_may_ask_four_flop_too(monkeypatch):
    """31/12 chu vi "Cho coc toi 4": miner hoc tu vi dau bang, khong nam trong nhom 60, cung duoc coc 3 FLOP cho phien dai."""
    WAITS.clear()
    assert _dear(monkeypatch, members=(), extra=(B,), pace=33000)[1] == [(1, "35", "4", "4", "0", "1", [3])]
    assert WAITS == [("6600", 11100.0)] and os.environ["FLOP_DIRECT_TIMEOUT_SEC"] == "4500"
    WAITS.clear()
    _dear(monkeypatch)                                          # nhom 60 cua chu vi: han cho nhu cu
    assert WAITS == [("4500", 9000.0)]
    assert [x[2] for x in _dear(monkeypatch, members=(), extra=(B,), price=5)[1]] == ["1.5"] * 1


def test_costly_offer_is_refused_for_anything_else(monkeypatch):
    normal = (2, "8", "1.5", "1.6", None, None, [])                # loi chay nhu cu va KHONG thay offer 3 FLOP
    for kw in ({"room": "2.9"}, {"room": "0"}, {"price": 5}, {"pace": 15000}, {"members": ()}, {"allowed": False}, {"deadline": 5000.0}):
        assert set(map(str, _dear(monkeypatch, **kw)[1])) == {str(normal)}, kw


def test_missed_costly_offer_never_falls_back_to_a_short_session(monkeypatch):
    r, got = _dear(monkeypatch, outcomes=("backoff", "opened"))
    assert r["outcome"] == "opened" and [x[1:3] for x in got] == [("39", "4"), ("39", "4")]


def test_cheap_offer_keeps_the_low_ceiling(monkeypatch):
    assert [x[1:4] for x in _dear(monkeypatch, price=1)[1]] == [("30", "1.5", "1.6")]


def test_short_offer_waits_for_a_long_one_but_not_forever(monkeypatch):
    """30/12 15:25: vong hoi dung ngay khi thay 5DXBdwW8 (ngoai nhom, 8 luot) nen khong bao gio cho miner 3 FLOP."""
    def run(at, room="8"):
        t, got = [1000.0], []
        _dear(monkeypatch, room=room)                              # dat moi truong
        monkeypatch.setenv("FORK_LONG_ROOM", room)
        ns = _ns()
        ns["_fork_rule_ok"] = lambda m: True

        def core(st, **k):
            got.append((os.environ["FLOP_DIRECT_TURNS"], round(t[0] - 1000)))
            return {"outcome": "opened", "opened": 1}
        ns["_fork_offer_wrap"](core, sleep=lambda s: t.__setitem__(0, t[0] + s))(
            {}, offers_fn=lambda m, h: [_row(1, 1200)] if m == A else [_row(3)] if t[0] - 1000 >= at else [],
            now=1000, clock=lambda: t[0], deadline=9000.0)
        return got
    assert run(60) == [("39", 60)]
    assert run(9999) == [("8", 240)]                               # khong co phien dai: van mo phien ngan
    assert run(60, room="2") == [("8", 0)]                         # vi khong du coc 3: khong cho


def test_a_lost_offer_without_a_transaction_keeps_the_hunt(monkeypatch):
    ns = _ns()
    st = {fd.KEY: {"last_attempt": 50, "miners": {"x": {"wait_why": "no live offer (likely taken)", "wait_until": 350}}}}
    assert ns["_fork_free"](st, (40, "None"))
    st[fd.KEY]["miners"]["x"]["wait_why"] = "settle failed"
    assert not ns["_fork_free"](st, (40, "None"))


def test_costly_sessions_run_past_thirty_two_turns():
    """30/12: nhom miner coc 3-4 FLOP da cho vi khac 60-156M G_n; 30 luot chi ~48M."""
    assert [g.dear_turns(p, 3600, 4500) for p in (15000, 27000, 40000, 56000, 90000)] == [0, 30, 39, 55, 64]
    assert g.dear_turns(56000, 1200, 4500) == 0 and g.dear_turns(0, 3600, 4500) == 0


def test_core_turn_ceiling_is_lifted_for_one_call_only():
    src = ("import os\nMAX_TURNS = 32\nOTHER = 32\ndef config():\n    n = int(os.environ['FLOP_DIRECT_TURNS'])\n"
           "    return {'turns': n}, ['x'] if n > MAX_TURNS else []\n")
    ns = {}
    exec(src, ns)
    os.environ["FLOP_DIRECT_TURNS"] = "8"
    try:
        assert g.accepted(55, ns["config"])[0] == 32                  # loi khong cho noi: ve 32
        old = g.lift(ns["config"])
        assert old == {"MAX_TURNS": 32} and ns["OTHER"] == 32 and g.accepted(55, ns["config"])[0] == 55
        ns["config"].__globals__.update(old)
        assert ns["MAX_TURNS"] == 32
    finally:
        os.environ.pop("FLOP_DIRECT_TURNS", None)


def test_costly_session_too_long_for_the_run_is_shortened(monkeypatch):
    """30/12 17:20-17:57: 7 lan dat 53-59 luot deu 'run_budget' va khong thu it luot hon."""
    r, got = _dear(monkeypatch, pace=60000, outcomes=("run_budget", "run_budget", "run_budget", "opened"))
    assert r["outcome"] == "opened" and [x[1] for x in got] == ["59", "50", "46", "42"]
    assert {x[2:6] for x in got} == {("4", "4", "0", "1")}


def test_shortening_ends_and_never_goes_below_a_long_session(monkeypatch):
    r, got = _dear(monkeypatch, pace=60000, outcomes=("run_budget",))
    assert r["outcome"] == "run_budget" and [x[1] for x in got] == ["59", "50", "46", "42", "38", "34", "30", "28"]
    assert g.fewer(28) == 0 and g.fewer(30) == 28


def test_offer_taken_before_the_block_keeps_hunting():
    """30/12 12:15-12:43Z: lenh mo phien coc 3 het han trong hang cho, khong mat phi, nhung ca luot dung lai."""
    miss, st = _ns()["_fork_missed"], {"flop_direct": {"last_attempt": 5}}
    why = "offer của miner 5D2Qy1Gs… hết hạn trước khi lệnh mở vào khối"
    before = (None, "None")
    assert miss({"outcome": "offer_taken", "detail": why}, st, before)
    for bad in ({"detail": "lệnh mở bị từ chối trong khối"}, {"detail": why, "opened": 1}, {"detail": why, "booked": 1}):
        assert not miss({"outcome": "offer_taken", **bad}, st, before)


def test_extra_miners_only_get_more_turns(monkeypatch):
    """31/12: miner hoc tu vi dau bang duoc chay dai, nhung van >= 80% PAID."""
    pool = {l.split()[0] for l in open("fork_miner_pool.txt", encoding="utf-8") if l.startswith("5")}
    extra = [m for m in g.turn_members() if m not in g.members()]
    assert len(extra) >= 20 and set(extra) <= pool and g.turn_members()[:60] == g.members()
    m = extra[0]
    assert fs.floor_rate(m, 30) == fs.MIN_RATE
    fn = lambda *_: [_row(1.4, 3600)]
    got = g.plan([(m, HX, "x")], fn, Decimal("1.5"), 4500, lambda _: 18700)
    assert len(got) == 1 and got[0][1] >= 16
    assert m in {e[0] for e in g.extra_entries(set())}
    assert g.plan([(A, HX, "x")], fn, Decimal("1.5"), 4500, lambda _: 18700) == []
