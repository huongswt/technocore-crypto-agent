"""23/12: vi khong tut duoi 5 khi mo 2 phien song song; explorer 503 o tung kenh khong lam bot ngung mo."""
from decimal import Decimal as D

import pytest

import fork_core_guard as g

R, E, M = D("5.39"), D("1.15"), D(100)


def _core_opens(b):
    """Loi: moi phien chi can so du kha dung (da tru phan chua + phi) con >= coc."""
    return max(0, int((b - R - D("0.99")) / E))


@pytest.mark.parametrize("bal", ["7.4", "7.6", "8.9", "9.178", "9.6", "9.7", "12.66", "14.977", "60"])
def test_wallet_never_ends_below_5(bal):
    b = D(bal)
    n = _core_opens(g.cap_balance(b, M, R, E))
    assert b - n * (E + D("1.167")) >= 5
    assert n == min(_core_opens(b), int((b - 5) / (E + D("1.17"))))      # khong mo it hon muc can thiet


def test_the_19h52_case_opens_one_not_two():
    assert _core_opens(D("9.178")) == 2 and _core_opens(g.cap_balance(D("9.178"), M, R, E)) == 1


def test_hold_run_and_small_wallet_unchanged():
    assert g.cap_balance(D("9"), M, D(1000000), E) == 9 and g.cap_balance(D("5.2"), M, R, E) == D("5.2")


def test_balance_guard_reads_env_and_survives_errors(monkeypatch):
    monkeypatch.setenv("FLOP_DIRECT_FEE_RESERVE", "5.39")
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "1.15")
    monkeypatch.delenv("FORK_KEEP_FLOP", raising=False)
    pm = lambda: D("0.01")
    assert g.balance_guard(lambda a: 9.178, lambda: D(1), pm)("x") == pytest.approx(7.63)
    assert g.balance_guard(lambda a: 9.178, lambda: 1 / 0, pm)("x") == 9.178
    assert g.balance_guard(lambda a: 9.178, None, pm)("x") == 9.178
    assert g.balance_guard(lambda a: None, lambda: D(1), pm)("x") is None


def test_fetch_falls_back_to_the_wallet_list_once():
    calls = []

    def rows():
        calls.append(1)
        return {"0xab": {"channelId": "0xAB", "paymentStatus": "PAID"}}

    def bad(cid):
        raise OSError("503")
    f = g.fetch_guard(bad, rows)
    assert f("0xAB")["paymentStatus"] == "PAID" and f("0xab") and calls == [1]
    with pytest.raises(OSError):
        f("0xcd")
    ok = g.fetch_guard(lambda c: None, lambda: 1 / 0)
    assert ok("0xab") is None                          # 404 (None) la cau tra loi that, khong thay the


def test_list_rows_retries_then_gives_up():
    class R1:
        status_code = 503
    naps = []
    assert g.list_rows(lambda *a, **k: R1(), naps.append) == {} and naps == [3, 3]


def test_wrap_only_changes_the_two_inputs():
    seen = {}
    out = g.wrap(lambda st, **k: seen.update(k) or "r", lambda: D(1))({}, network="testnet", balance_fn=len, fetch_channel=len, x=1)
    assert out == "r" and seen["x"] == 1 and seen["balance_fn"] is not len and seen["fetch_channel"] is not len
    g.wrap(lambda st, **k: seen.update(k), lambda: D(1))({}, network="devnet", fetch_channel=len)
    assert seen["fetch_channel"] is len


def test_patch_appends_a_valid_wrapper():
    src = open("fork_patch.py", encoding="utf-8").read()
    assert "fork_core_guard" in src and src.index("fork_core_guard") < src.index("\nsys.exit(0)")


@pytest.mark.parametrize("bal", ["7.53", "7.6", "9.7", "9.75", "12.1", "14.54", "20.85", "60"])
@pytest.mark.parametrize("core_takes_tip", [False, True])
def test_tip_is_counted_and_wallet_stays_above_5(bal, core_takes_tip):
    b, t = D(bal), D("0.15")
    seen = g.cap_balance(b, M, R, E, tip=t)
    n = max(0, int((seen - R - D("0.99")) / (E + (t if core_takes_tip else 0))))
    assert seen <= b and b - n * (E + D("1.167") + t) >= 5
    if D("7.6") < b < 30:
        assert n == int((b - 5) / (E + D("1.17") + t))


def test_owner_tip_015_in_workflow_and_env(monkeypatch):
    y = open(".github/workflows/agent_cron.yml", encoding="utf-8").read()
    assert "FLOP_DIRECT_OPEN_TIP: ${{ vars.FLOP_DIRECT_OPEN_TIP || '0.15' }}" in y
    monkeypatch.setenv("FLOP_DIRECT_OPEN_TIP", "0.15")
    assert g.open_tip() == D("0.15")
    monkeypatch.delenv("FLOP_DIRECT_OPEN_TIP")
    assert g.open_tip() == 0


@pytest.mark.parametrize("bal", ["6.8", "6.9", "7.14", "7.53", "8.8", "9.61", "12.08", "14.54", "20.85", "60"])
def test_offer_escrow_any_mix_keeps_wallet_above_5(bal):
    """Coc theo offer 0.45-1.15: thu moi cach tron, loi chi dem tong coc."""
    import itertools
    b, t = D(bal), D("0.15")
    x = g.offer_balance(b, M, R, tip=t) - R - D("0.99")
    assert x + R + D("0.99") <= b
    for lo, hi in itertools.product(("0.45", "0.5", "0.8"), ("1.0", "1.15")):
        for highs in range(0, 4):
            left, spent = x, D(0)
            for e in [D(hi)] * highs + [D(lo)] * 60:
                if e <= left:
                    left -= e
                    spent += e + D("1.167") + t
            assert b - spent >= 5, (lo, hi, highs)


def test_offer_escrow_opens_more_cheap_channels():
    f = lambda b: int((g.offer_balance(D(b), M, R, tip=D("0.15")) - R - D("0.99")) / D("0.5"))
    assert f("9.61") == 2 and f("12.08") == 3 and f("14.54") == 5
    assert g.offer_balance(D(9), M, D(1000000)) == 9


def test_guard_uses_offer_mode_from_env(monkeypatch):
    for k, v in (("FLOP_DIRECT_FEE_RESERVE", "5.39"), ("FLOP_DIRECT_MAX_FLOP", "1.15"), ("FLOP_DIRECT_OPEN_TIP", "0.15"),
                 ("FLOP_DIRECT_ESCROW_FROM_OFFER", "on")):
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("FORK_KEEP_FLOP", raising=False)
    assert g.balance_guard(lambda a: 9.61, lambda: D(1), lambda: D("0.01"))("x") == pytest.approx(float(g.offer_balance(D("9.61"), M, R, tip=D("0.15"))))


def _offer_env(monkeypatch):
    for k, v in (("FLOP_DIRECT_FEE_RESERVE", "5.39"), ("FLOP_DIRECT_MAX_FLOP", "1.15"), ("FLOP_DIRECT_OPEN_TIP", "0.15"),
                 ("FLOP_DIRECT_ESCROW_FROM_OFFER", "on"), ("FLOP_DIRECT_MAX_PER_RUN", "8"), ("FLOP_DIRECT_PARALLEL", "2")):
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("FORK_KEEP_FLOP", raising=False)


def test_one_channel_mode_takes_a_1_flop_offer_at_7_92(monkeypatch):
    """28/12 13:21: vi 7.92 chi bao du 0.89 -> khong mo duoc offer 1 FLOP."""
    _offer_env(monkeypatch)
    import os
    seen = {}

    def core(state, **kw):
        seen.update(avail=D(str(kw["balance_fn"]("x"))) - R - D("0.99"), env=[os.environ[k] for k in g.ONE])
        return "r"
    run = lambda b: g.wrap(core, lambda: D("0.01"))({}, network="testnet", balance_fn=lambda a: b, fee_fn=lambda: D(1))
    assert run(7.92) == "r" and seen["avail"] == pytest.approx(D("1.15"), abs=D("0.001")) and seen["env"] == ["1", "1"]
    assert [os.environ[k] for k in g.ONE] == ["8", "2"]
    run(12.55)                                           # du nhieu kenh: nhu cu
    assert seen["env"] == ["8", "2"]
    run(5.6)                                             # khong du kenh nao: nhu cu, loi tu chan
    assert seen["env"] == ["8", "2"] and seen["avail"] < 0


@pytest.mark.parametrize("cents", range(500, 1300, 7))
def test_one_channel_mode_keeps_wallet_above_5(cents):
    b, t, core = D(cents) / 100, D("0.15"), R + D("0.99")
    x = g.single_balance(b, M, R, D("1.15"), tip=t)
    if x is not None:
        assert D("0.45") <= x - core <= D("1.15") and x <= b
        assert b - (x - core) - D("1.17") - t >= 5
        assert x > g.offer_balance(b, M, R, tip=t)
    assert g.single_balance(b, M, D(1000000), D("1.15"), tip=t) is None


def test_one_channel_mode_stops_after_a_failed_open_cost_the_fee(monkeypatch):
    _offer_env(monkeypatch)
    bal, asked = [7.92], []

    def core(state, **kw):
        first = kw["ready_fn"]("m1")
        bal[0] = 6.6                                     # lenh mo hong, mat phi
        return first, kw["ready_fn"]("m2")
    a, b = g.wrap(core, lambda: D("0.01"))({}, network="testnet", balance_fn=lambda a: bal[0], fee_fn=lambda: D(1),
                                          ready_fn=lambda m: asked.append(m) or "")
    assert a == "" and ">= 5" in b and asked == ["m1"]


def test_one_channel_mode_read_error_runs_as_before(monkeypatch):
    _offer_env(monkeypatch)
    import os

    def bad(a):
        raise OSError
    assert g.wrap(lambda st, **k: os.environ["FLOP_DIRECT_PARALLEL"], lambda: D("0.01"))({}, balance_fn=bad, fee_fn=lambda: D(1)) == "2"


def test_long_channel_room_keeps_five_flop(monkeypatch):
    """30/12: coc toi 4 cho phien dai: vi 10 o 100x con cho 3.68; luot dang GIU hoac doc loi -> 0."""
    import fork_core_guard as fcg
    for k, v in (("FLOP_DIRECT_FEE_RESERVE", "5.39"), ("FLOP_DIRECT_MAX_FLOP", "4"), ("FLOP_DIRECT_OPEN_TIP", "0.15"),
                 ("FLOP_DIRECT_ESCROW_FROM_OFFER", "on"), ("FORK_KEEP_FLOP", "5")):
        monkeypatch.setenv(k, v)
    fee, per = lambda: D("1.1"), lambda: D("0.011")
    assert fcg.long_room(lambda a: 10, fee, per) .startswith("3.68")
    monkeypatch.setenv("FORK_ONE", "1")
    for bal in (9.4, 10, 14, 20, 32):                              # 1 kenh coc 3: bao du cho loi, sau khi mo vi van >= 5
        said = D(str(fcg.balance_guard(lambda a: bal, fee, per)("x")))
        assert said - D("5.39") - D("0.99") >= 3 and D(str(bal)) - 3 - D("1.32") >= 5
    monkeypatch.setenv("FLOP_DIRECT_FEE_RESERVE", "1000000")
    assert fcg.long_room(lambda a: 10, fee, per) == "0"
    assert fcg.long_room(lambda a: 1 / 0, fee, per) == "0"


def test_patch_step_installs_every_guard(tmp_path):
    """30/12 14:59-16:50: chu thich co ten fork_core_guard lam buoc va tuong da gan phan giu 5 FLOP -> bo qua, khong ai hay."""
    import shutil
    import subprocess
    import sys
    for f in ("flop_direct.py", "agent_cron.py", "flop_agent_claim.py", "flop_gateway.py", "fork_patch.py"):
        shutil.copy(f, tmp_path)
    out = subprocess.run([sys.executable, "fork_patch.py"], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8",
                         env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"}).stdout
    src = (tmp_path / "flop_direct.py").read_text(encoding="utf-8")
    assert "run_step = _fcg.wrap(run_step, fee_per_mult)" in src and "run_step = _fork_offer_wrap(run_step)" in src
    assert "giu so du + doc kenh du phong: thieu" not in out
    compile(src, "flop_direct.py", "exec")
