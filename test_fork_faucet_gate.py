"""Fork 14/12: cong han muc faucet — khong bao gio xin khi 24h con thieu cho khoan 2 x da chi."""
import fork_faucet_gate as g

D = 86400
W = g.WALLET
FAUCET = "5FaucetSigner"


def tx(ts, amount, dest=W):
    return {"success": True, "sender": FAUCET, "timestamp": ts * 1000, "hash": f"0x{ts}",
            "section": "balances", "method": "transferKeepAlive", "params": [dest, str(int(amount * 1e18))]}


def ch(ts, escrow, status):
    return {"openedAt": ts * 1000, "escrow": str(int(escrow * 1e18)), "paymentStatus": status}


# --- hold_until ---------------------------------------------------------------
def test_case_14_12_holds():
    # da nhan 991 FLOP trong 24h, da chi 102 -> du kien 204: phai GIU toi khi du cho
    gr = [(0, 15), (7500, 29), (14000, 57), (23000, 113), (30000, 225), (38000, 448), (44000, 104)]
    h = g.hold_until(68000, gr, 102.22)
    assert h is not None
    room = 1000 - sum(a for t, a in gr if h - t < D)
    assert room >= 204.44 - 0.5


def test_room_enough_claims_now():
    assert g.hold_until(10 * D, [(10 * D - 100, 300)], 100) is None


def test_old_grants_ignored():
    assert g.hold_until(3 * D, [(0, 1000)], 400) is None


def test_floor_10_and_cap_1000():
    assert g.hold_until(D, [(D - 10, 995)], 0) is not None          # du kien toi thieu 10 > con 5
    h = g.hold_until(D, [(D - 10, 10)], 900)                       # du kien 1800 -> tran 1000
    assert h == D - 10 + D + 120


def test_hold_time_is_first_moment_with_room():
    gr = [(100, 400), (200, 300), (300, 290)]
    h = g.hold_until(1000, gr, 150)                                  # du kien 300, con 10
    assert h == 100 + D + 120                                        # sau khi 400 het han: con 410


# --- spent_after (than trong) ---------------------------------------------------
def test_spent_counts_pending_skips_refunds():
    rows = [ch(100, 50, "PAID"), ch(100, 20, "PENDING"), ch(100, 30, "REFUNDED"), ch(10, 99, "PAID")]
    assert abs(g.spent_after(rows, 50) - 70) < 1e-9


# --- read_state / main: loi -> GIU ---------------------------------------------
def _fake(monkeypatch, txs, chans):
    def get(path, params):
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
    assert "env.FORK_FAUCET_HOLD == '1' && 'off' || vars.FLOP_FAUCET_ENABLED" in y
    assert y.index("fork_faucet_gate.py") < y.index("- name: Run signed agent")


def test_claim_check_holds_when_spend_grew_inside_run(monkeypatch):
    # 14/12 20:16: gate dau luot thay chi 0, trong luot mo phien 173.72 -> luc xin phai GIU (con 88 < 347).
    import fork_faucet_gate as g
    now = 1_800_000_000.0
    monkeypatch.setattr(g, "read_state", lambda n: ([(now - 3600, 912.0)], 173.72))
    ok, why, until = g.claim_check(now)
    assert not ok and until and "GIU" in why
    monkeypatch.setattr(g, "read_state", lambda n: ([(now - 3600, 500.0)], 173.72))
    assert g.claim_check(now)[0] is True
    monkeypatch.setattr(g, "read_state", lambda n: None)
    ok, _, until = g.claim_check(now)
    assert not ok and until == now + 300


def test_patch_wraps_claim_run_step():
    src = open("fork_patch.py", encoding="utf-8").read()
    assert "_fork_gate_wrap" in src and "claim_check" in src
