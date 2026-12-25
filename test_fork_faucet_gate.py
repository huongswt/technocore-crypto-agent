"""Fork 14/12: cong han muc faucet — khong bao gio xin khi 24h con thieu cho khoan 2 x da chi."""
import time

import pytest
import fork_faucet_gate as g

D = 86400
CHAIN_GRANTS = g.chain_grants
W = g.WALLET
FAUCET = "5FaucetSigner"


def tx(ts, amount, dest=W):
    return {"success": True, "sender": FAUCET, "timestamp": ts * 1000, "hash": f"0x{ts}",
            "section": "balances", "method": "transferKeepAlive", "params": [dest, str(int(amount * 1e18))]}


def ch(ts, escrow, status):
    return {"openedAt": ts * 1000, "escrow": str(int(escrow * 1e18)), "paymentStatus": status}


# --- hold_until ---------------------------------------------------------------
@pytest.fixture(autouse=True)
def _no_chain(monkeypatch, tmp_path):
    monkeypatch.setattr(g, "wallet_mark", lambda back=0: None)
    monkeypatch.setattr(g, "_state_file", lambda: str(tmp_path / "state.json"))
    monkeypatch.setattr(g, "chain_grants", lambda now: None)


def test_case_14_12_holds():
    # da nhan 991 FLOP trong 24h, da chi 102 -> du kien 204: phai GIU toi khi du cho
    gr = [(0, 15), (7500, 29), (14000, 57), (23000, 113), (30000, 225), (38000, 448), (44000, 104)]
    h = g.hold_until(68000, gr, 102.22, wait_max=10 ** 9)
    assert h is not None
    room = 1000 - sum(a for t, a in gr if h - t < D)
    assert room >= 204.44 - 0.5
    # 15/12: cho tron khoan qua 6 gio -> con 9 < 10 nen giu toi luc co >= 10 cho (khoan 15 het han)
    h2 = g.hold_until(68000, gr, 102.22, wait_max=6 * 3600)
    assert h2 == 0 + D + 120


def test_room_enough_claims_now():
    assert g.hold_until(10 * D, [(10 * D - 100, 300)], 100) is None


def test_old_grants_ignored():
    assert g.hold_until(3 * D, [(0, 1000)], 400) is None


def test_floor_10_and_cap_1000():
    assert g.hold_until(D, [(D - 10, 995)], 0) is not None          # du kien toi thieu 10 > con 5
    h = g.hold_until(D, [(D - 10, 10)], 900, wait_max=10 ** 9)                       # du kien 1800 -> tran 1000
    assert h == D - 10 + D + 120


def test_hold_time_is_first_moment_with_room():
    gr = [(100, 400), (200, 300), (300, 290)]
    h = g.hold_until(1000, gr, 150, wait_max=10 ** 9)                # du kien 300, con 10
    assert h == 100 + D + 120                                        # sau khi 400 het han: con 410


# --- spent_after (than trong) ---------------------------------------------------
def test_spent_counts_pending_skips_refunds():
    rows = [ch(100, 50, "PAID"), ch(100, 20, "PENDING"), ch(100, 30, "REFUNDED"), ch(10, 99, "PAID")]
    assert abs(g.spent_after(rows, 50) - 70) < 1e-9


# --- read_state / main: loi -> GIU ---------------------------------------------
def _fake(monkeypatch, txs, chans):
    def get(path, params, tries=6):
        if path.startswith("accounts/"):
            off = params.get("offset", 0)
            return {"data": txs[off:off + 50]} if txs is not None else None
        return {"data": chans} if chans is not None else None
    monkeypatch.setattr(g, "_get", get)


def test_read_state_ok(monkeypatch):
    now = 5 * D
    _fake(monkeypatch, [tx(now - 100, 448), tx(now - 5000, 225)], [ch(now - 50, 102, "PAID")])
    grants, spent = g.read_state(now)
    assert sorted(a for _, a in grants) == [225, 448] and abs(spent - 102) < 1e-9


def test_explorer_down_returns_none(monkeypatch):
    _fake(monkeypatch, None, [])
    assert g.read_state(5 * D) is None
    _fake(monkeypatch, [tx(5 * D - 10, 10)], None)
    assert g.read_state(5 * D) is None


def test_partial_history_returns_none(monkeypatch):
    now = 5 * D
    _fake(monkeypatch, [tx(now - i, 1) for i in range(400)], [])        # 400 tx, chua toi 24h
    assert g.read_state(now) is None


def test_too_many_channels_returns_none(monkeypatch):
    now = 5 * D
    _fake(monkeypatch, [tx(now - 10000, 10)], [ch(now - i, 1, "PAID") for i in range(60)])
    assert g.read_state(now) is None


def test_main_holds_on_error(monkeypatch, tmp_path):
    env = tmp_path / "env"
    monkeypatch.setenv("GITHUB_ENV", str(env))
    monkeypatch.setattr(g, "read_state", lambda now: None)
    g.main()
    assert "FORK_FAUCET_HOLD=1" in env.read_text()


def test_main_claims_when_room(monkeypatch, tmp_path):
    env = tmp_path / "env"
    monkeypatch.setenv("GITHUB_ENV", str(env))
    monkeypatch.setattr(g, "read_state", lambda now: ([(now - 100, 50)], 20.0))
    g.main()
    assert not env.exists()


def test_workflow_wires_hold():
    import pathlib
    y = pathlib.Path(".github/workflows/agent_cron.yml").read_text(encoding="utf-8")
    assert "python fork_faucet_gate.py" in y
    # 25/12 chu vi: chi may nha xin faucet -> GitHub tat ca hai duong xin, tru khi FORK_GITHUB_FAUCET=on
    assert "(env.FORK_FAUCET_HOLD == '1' || vars.FORK_GITHUB_FAUCET != 'on') && 'off' || vars.FLOP_FAUCET_ENABLED" in y
    assert "FLOP_FAUCET_AGENT_CLAIM: ${{ vars.FORK_GITHUB_FAUCET || 'off' }}" in y
    assert y.index("fork_faucet_gate.py") < y.index("- name: Run signed agent")


def test_claim_check_holds_when_spend_grew_inside_run(monkeypatch):
    # 14/12 20:16: gate dau luot thay chi 0, trong luot mo phien 173.72 -> luc xin phai GIU (con 88 < 347).
    import fork_faucet_gate as g
    now = 1_800_000_000.0
    monkeypatch.setattr(g, "WAIT_MAX", 6 * 3600)
    monkeypatch.setattr(g, "read_state", lambda n: ([(now - D + 1800, 912.0)], 173.72))
    ok, why, until = g.claim_check(now)                              # du cho sau 32 phut -> GIU cho tron 347
    assert not ok and until == now + 1800 + 120 and "GIU" in why
    monkeypatch.setattr(g, "read_state", lambda n: ([(now - 3600, 912.0)], 173.72))
    ok, why, until = g.claim_check(now)                              # phai cho 23 gio -> xin ngay 88 con trong
    assert ok and "~88" in why
    monkeypatch.setattr(g, "read_state", lambda n: ([(now - 3600, 500.0)], 173.72))
    assert g.claim_check(now)[0] is True
    monkeypatch.setattr(g, "read_state", lambda n: None)
    ok, _, until = g.claim_check(now)
    assert not ok and until == now + 300


def test_patch_wraps_claim_run_step():
    src = open("fork_patch.py", encoding="utf-8").read()
    assert "_fork_gate_wrap" in src and "claim_check" in src


# --- 15/12: khong bo phi tran khi phai cho lau --------------------------------
def test_short_wait_holds_for_full_amount():
    now = 10 * D
    gr = [(now - D + 2 * 3600, 600), (now - 3600, 340)]              # con 60, du kien 400; 2 gio nua du cho
    assert g.hold_until(now, gr, 200, wait_max=6 * 3600) == now - D + 2 * 3600 + D + 120
    assert g.hold_until(now, gr, 200) is None                         # 15/12 chu vi: bo cho 24h -> xin ngay


def test_long_wait_claims_remaining_room_now():
    now = 10 * D
    gr = [(now - 3 * 3600, 600), (now - 3600, 340)]                  # con 60, phai cho 21 gio -> xin 60 ngay
    assert g.hold_until(now, gr, 200) is None


def test_long_wait_tiny_room_waits_for_ten():
    now = 10 * D
    gr = [(now - 20 * 3600, 30), (now - 3600, 965)]                   # con 5 < 10; 4 gio nua khoan 30 het han
    assert g.hold_until(now, gr, 400) == now - 20 * 3600 + D + 120


def test_policy_beats_strict_hold_in_simulation():
    import math
    def run(wait_max, H=120):
        G = [(-11.13, 15), (-8.53, 28), (-7.18, 45), (-5.85, 89), (-4.93, 174), (-3.73, 88), (3.53, 168), (4.48, 333)]
        G = [(t * 3600, a) for t, a in G]
        t, spent, got, busy = 5.07 * 3600, 329.16, 0.0, 0
        while t < H * 3600:
            if t >= busy and spent > 0:
                h = g.hold_until(t, G, spent, wait_max=wait_max)
                if h is None:
                    room = 1000 - sum(a for x, a in G if t - x < D)
                    amt = min(room, min(1000, max(10, 2 * spent)))
                    G.append((t, amt)); got += amt; spent = amt; busy = t + 2700 * math.ceil(amt / 200)
            t += 600
        return got
    assert run(6 * 3600) > run(10 ** 9) + 500


import pytest as _pt


@_pt.fixture(autouse=True)
def _cap1000(monkeypatch):
    """Cac bai cu viet cho tran 1000; tran that doc tu /limits (refresh_cap) -> tat mang trong test."""
    monkeypatch.setattr(g, "CAP", 1000.0)
    monkeypatch.setattr(g, "refresh_cap", lambda get=None: g.CAP)


def test_refresh_cap_reads_limits(monkeypatch):
    monkeypatch.undo()
    class R:
        def json(self): return {"agent": {"rolling24HourCapFlop": 100}}
    assert g.refresh_cap(get=lambda *a, **k: R()) == 100.0
    assert g.hold_until(0, [(0, 95.0)], 10.0, wait_max=0) is not None


# --- 23/12: explorer loi nhung vi chua doi -> dung lai so da doc -----------------
def test_state_reused_only_while_wallet_unchanged(monkeypatch):
    now, mark, live = 9e5, ["A"], [([(now0, 10.0)], 5.75) for now0 in (8e5,)][0]
    monkeypatch.setattr(g, "wallet_mark", lambda back=0: mark[0])
    monkeypatch.setattr(g, "read_state", lambda n: live)
    assert g.state(now) == live
    monkeypatch.setattr(g, "read_state", lambda n: None)          # explorer sap
    assert g.state(now + 600) == live
    assert g.state(now + g.STATE_MAX) is None                     # qua cu
    mark[0] = "B"                                                 # vi vua nhan / chi
    assert g.state(now + 600) is None
    mark[0] = None                                                # RPC cung sap -> GIU
    assert g.state(now + 600) is None


def test_state_not_saved_when_wallet_just_changed(monkeypatch):
    monkeypatch.setattr(g, "wallet_mark", lambda back=0: "cu" if back else "moi")
    monkeypatch.setattr(g, "read_state", lambda n: ([], 1.0))
    assert g.state(100.0) == ([], 1.0)
    monkeypatch.setattr(g, "read_state", lambda n: None)
    assert g.state(200.0) is None                                 # explorer co the chua kip -> khong tin so cu


def _chain(events):
    """events: {khoi: (them nonce, them so du)} -> ham doc (nonce, so du) tai mot khoi."""
    return lambda b: (sum(n for k, (n, _) in events.items() if k <= b), round(50 + sum(x for k, (_, x) in events.items() if k <= b), 6))


def test_chain_grants_finds_every_grant():
    ev = {40000: (0, 10.0), 45000: (1, -2.317), 52000: (0, 11.0), 52010: (1, -2.317), 60000: (1, -1.02), 61000: (0, 1.15)}
    got = CHAIN_GRANTS(1e6, read=_chain(ev), head=70000, stamp=lambda b: 1e6 - (70000 - b) * 1.6)
    assert len(got) == 2 and 10 <= got[0][1] < 10.3 and 11 <= got[1][1] < 11.3          # lenh mo va hoan coc khong bi tinh la faucet
    assert abs(got[0][0] - (1e6 - 30000 * 1.6)) < 60


def test_chain_grants_incremental_equals_full():
    ev = {40000: (0, 10.0), 45000: (1, -2.317), 71000: (0, 11.0), 71200: (1, -2.317), 71990: (0, 10.0)}
    base, n = _chain(ev), []
    def read(b): n.append(b); return base(b)
    st = lambda b: 1e6 - (70000 - b) * 1.6
    CHAIN_GRANTS(1e6, read=read, head=70000, stamp=st)
    first = len(n); n.clear()
    inc = CHAIN_GRANTS(1e6 + 3200, read=read, head=72000, stamp=st)
    assert len(n) < first and min(n) > 69000                      # chi doc phan moi
    full = CHAIN_GRANTS(1e6 + 3200, read=base, head=72000, stamp=st, cache=False)
    assert [a for _, a in inc] == [a for _, a in full] == [10.0, 11.0, 10.0]
    again = CHAIN_GRANTS(1e6 + 3300, read=base, head=72060, stamp=st)      # khoan o sat dau chain khong bi dem hai lan / mat
    assert [a for _, a in again] == [10.0, 11.0, 10.0]


def test_chain_grants_unknown_when_incomplete():
    def bad(b): raise ValueError("rpc")
    assert CHAIN_GRANTS(1e6, read=bad, head=70000, stamp=lambda b: 0) is None
    assert CHAIN_GRANTS(1e6, read=_chain({}), head=70000, stamp=lambda b: 1e6 - 3600) is None   # chua du 24 gio


def test_read_state_falls_back_to_chain(monkeypatch):
    monkeypatch.setattr(g, "explorer_grants", lambda now: None)
    monkeypatch.setattr(g, "chain_grants", lambda now: [(1000, 10.0)])
    monkeypatch.setattr(g, "_get", lambda p, q: {"data": [ch(2000, 1.15, "PAID"), ch(500, 1.15, "PAID")]})
    assert g.read_state(5000) == ([(1000, 10.0)], 1.15)


def test_owner_cadence_one_send_a_minute(monkeypatch):
    """Chu vi 25/12: 60 giay xin mot lan (nhu ban chinh #437); faucet hen lau hon thi cho du. Ban va khong doi nhip nay."""
    import types
    src = open("fork_patch.py", encoding="utf-8").read()
    cg = src.split("_CG = r'''", 1)[1].split("'''", 1)[0]
    m = types.ModuleType("fac_patched")
    exec(compile(open("flop_agent_claim.py", encoding="utf-8").read() + cg, "fac_patched", "exec"), m.__dict__)
    assert [m.busy_pause(w)[0] for w in (None, 1, 28, 90)] == [60, 60, 60, 90]
    body = open("flop_agent_claim.py", encoding="utf-8").read()
    assert "pause, why = busy_pause(wait)" in body and "nap(pause)" in body      # ban goc van dung ham nay


# --- 24/12: da nhan ma chua chi du muc toi thieu -> khong xin (GitHub xin vo ich moi luot khi mang nghen) ---------
def test_no_spend_since_last_grant_holds(monkeypatch, tmp_path, capsys):
    env = tmp_path / "env"
    monkeypatch.setenv("GITHUB_ENV", str(env))
    now = time.time()
    monkeypatch.setattr(g, "read_state", lambda n: ([(n - 6 * 3600, 10.0)], 0.0))
    g.main()
    assert "FORK_FAUCET_HOLD=1" in env.read_text() and "can 0.5" in capsys.readouterr().out
    ok, why, until = g.claim_check(now)
    assert not ok and "GIU" in why and until == now + 300


def test_enough_spend_or_day_passed_claims():
    now = 10 * D
    assert g.hold_until(now, [(now - 3600, 10.0)], 0.5, cap=100) is None
    assert g.hold_until(now, [(now - D - 1, 10.0)], 0.0, cap=100) is None
    assert g.hold_until(now, [], 0.0, cap=100) is None                # vi moi: khong chan


def test_spent_counts_channel_settled_after_grant():
    old = {**ch(10, 1.15, "PAID"), "settlement": {"timestamp": 60_000}}
    before = {**ch(10, 9, "PAID"), "settlement": {"timestamp": 40_000}}
    assert abs(g.spent_after([old, before, ch(10, 5, "PAID")], 50) - 1.15) < 1e-9


def test_refresh_reads_min_spend_from_both_shapes(monkeypatch):
    monkeypatch.undo()
    monkeypatch.setattr(g, "NEED", 0.5)
    monkeypatch.setattr(g, "CAP", 1.0)
    ag = {"rolling24HourCapFlop": 100, "minimumRefillSpendFlop": "1.7"}
    for body in ({"agent": ag}, {"faucet": {"agent": ag}}):
        g.CAP, g.NEED = 1.0, 0.5
        class R:
            def json(self, b=body): return b
        assert g.refresh_cap(get=lambda *a, **k: R()) == 100.0 and g.NEED == 2.0
