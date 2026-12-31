import os
import shutil
import subprocess
import sys

import fork_strict as fs

NOW = 10_000_000_000_000  # ms


def ch(pay, age_min=120, settled_min=None, status=None):
    t = NOW - age_min * 60_000
    st = status or {"PAID": "settled", "REFUNDED": "timedout"}.get(pay, "open")
    return {"paymentStatus": pay, "status": st, "openedAt": t,
            "updatedAt": NOW - (settled_min if settled_min is not None else age_min - 5) * 60_000}


def good(n_paid=50):
    rows = [ch("PAID", age_min=30 + i, settled_min=20 + i) for i in range(n_paid)]
    return rows


def test_all_rules_pass():
    rate, why = fs.judge(good(), NOW)
    assert rate == 1.0 and why == ""


def test_needs_50_completed():
    rows = good(49) + [ch("LOCKED", age_min=5)] * 20
    assert fs.judge(rows, NOW)[0] is None


def test_rate_below_50_rejected():
    rows = good(24) + [ch("REFUNDED", age_min=500 + i) for i in range(26)]   # 24/50 = 48%
    rate, why = fs.judge(rows, NOW)
    assert rate is None and "48%" in why


def test_rate_79_rejected_80_passes():   # 19/12: bac san 80%
    rows = good(40) + [ch("REFUNDED", age_min=500 + i) for i in range(10)]
    assert fs.judge(rows, NOW)[0] == 0.8
    rows = good(39) + [ch("REFUNDED", age_min=500 + i) for i in range(11)]
    assert fs.judge(rows, NOW)[0] is None


def test_exactly_90_with_old_failures_passes():
    rows = good(45) + [ch("REFUNDED", age_min=500 + i) for i in range(5)]   # 45/50, loi o xa
    assert fs.judge(rows, NOW)[0] == 0.9


def test_one_recent_failure_allowed_two_rejected():   # 19/12: <= 1 het han trong 10 kenh gan nhat
    rows = good(49) + [ch("REFUNDED", age_min=29.1)]
    assert fs.judge(rows, NOW)[0] is not None
    rows.append(ch("REFUNDED", age_min=29.2))
    rate, why = fs.judge(rows, NOW)
    assert rate is None and "het han" in why


def test_top_tier_needs_85_zero_fail_and_60_min():
    assert fs.top_tier(good(50), NOW)
    assert not fs.top_tier(good(49) + [ch("REFUNDED", age_min=29.1)], NOW)                      # 1 het han gan day
    assert not fs.top_tier(good(42) + [ch("REFUNDED", age_min=500 + i) for i in range(8)], NOW)  # 84%
    old = [ch("PAID", age_min=200 + i, settled_min=90 + i) for i in range(50)]                  # PAID 90 phut truoc
    assert not fs.top_tier(old, NOW) and fs.judge(old, NOW)[0] == 1.0                            # chi dat bac san


def test_failures_beyond_window_ignored():
    rows = good(50) + [ch("REFUNDED", age_min=900 + i) for i in range(40)]
    assert fs.judge(rows, NOW)[0] == 1.0


def test_open_channels_do_not_count():
    rows = [ch("LOCKED", age_min=2)] * 30 + good(50)
    assert fs.judge(rows, NOW)[0] == 1.0


def test_no_paid_in_last_2h_rejected():
    rows = [ch("PAID", age_min=200 + i, settled_min=130 + i) for i in range(50)]
    rate, why = fs.judge(rows, NOW)
    assert rate is None and "120 phut" in why


def test_fetch_pages_until_50_completed():
    pages = {0: [ch("LOCKED", 2)] * 100, 100: [ch("PAID")] * 100, 200: [ch("PAID")] * 100}
    calls = []

    def get(url, **q):
        calls.append(q["offset"])
        return {"data": pages.get(q["offset"], [])}
    rows = fs.fetch("5X", get=get)
    assert calls == [0, 100] and len(rows) == 200


def test_fetch_error_first_page_none():
    assert fs.fetch("5X", get=lambda url, **q: None) is None


def test_reason_blocks_when_explorer_down():
    fs._cache.clear()
    assert fs.reason("5Y", get=lambda url, **q: None) == "khong doc duoc explorer"


def test_patch_applies_to_core(tmp_path):
    for f in ("flop_direct.py", "agent_cron.py", "fork_patch.py", "flop_agent_claim.py"):
        shutil.copy(f, tmp_path / f)
    out = subprocess.run([sys.executable, "-X", "utf8", "fork_patch.py"], cwd=tmp_path, capture_output=True,
                         text=True, stdin=subprocess.DEVNULL).stdout
    assert "fork patch: kiem miner truoc moi phien applied" in out
    src = (tmp_path / "flop_direct.py").read_text(encoding="utf-8")
    assert src.count("_fks.reason(") == 1 and "_fks_logged = set()" in src


def test_size_reason_keeps_only_14b_high_cap():
    import fork_strict as fs
    hi = [{"modelHash": fs.MODEL_14B, "capGflopsPerSec": 14000}] * 10
    lo = [{"modelHash": fs.MODEL_14B, "capGflopsPerSec": 3000}] * 10
    mid = [{"modelHash": fs.MODEL_14B, "capGflopsPerSec": 9400}] * 10
    assert fs.size_reason(mid) == ""
    assert "cap" in fs.size_reason([{"modelHash": fs.MODEL_14B, "capGflopsPerSec": 7100}] * 10)
    small = [{"modelHash": "0x" + "1" * 64, "capGflopsPerSec": 20000}] * 10
    assert fs.size_reason(hi) == ""
    assert "cap" in fs.size_reason(lo)
    assert "14B" in fs.size_reason(small)
    assert fs.size_reason([{"modelHash": fs.MODEL_14B, "capGflopsPerSec": 0}] * 5) == ""


def test_fork_patch_shortens_keys_import_backoff(tmp_path):
    import shutil, subprocess, sys
    for f in ("fork_patch.py", "flop_direct.py", "agent_cron.py", "fork_prompts.txt", "flop_agent_claim.py"):
        try:
            shutil.copy(f, tmp_path / f)
        except FileNotFoundError:
            pass
    out = subprocess.run([sys.executable, "-X", "utf8", "fork_patch.py"], cwd=tmp_path, capture_output=True,
                         text=True, stdin=subprocess.DEVNULL).stdout
    assert "fork patch: nghi keys import 10 phut applied" in out
    src = (tmp_path / "flop_direct.py").read_text(encoding="utf-8")
    assert 'g.update(wait_until=now + 600, wait_why="keys import")' in src


def test_cli_invalid_input_on_fallback_rpc_retries_official(tmp_path, monkeypatch):
    import importlib.util, json, shutil, subprocess, sys
    for f in ("fork_patch.py", "flop_direct.py", "agent_cron.py", "fork_prompts.txt", "flop_agent_claim.py"):
        try:
            shutil.copy(f, tmp_path / f)
        except FileNotFoundError:
            pass
    subprocess.run([sys.executable, "-X", "utf8", "fork_patch.py"], cwd=tmp_path, capture_output=True,
                   stdin=subprocess.DEVNULL)
    spec = importlib.util.spec_from_file_location("fd_patched", tmp_path / "flop_direct.py")
    fd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fd)
    monkeypatch.setenv("FORK_RPC_WSS", fd.FORK_WSS[1])
    calls = []

    def once(cmd, *a, **kw):
        u = cmd[cmd.index("--rpc") + 1]
        calls.append(u)
        if u == fd.FORK_WSS[1]:
            return 1, "", json.dumps({"ok": False, "code": "INVALID_INPUT", "message": "bad input"})
        return 0, json.dumps({"address": "5X"}), ""

    run = fd._fork_two_rpc(once)
    rc, so, _ = run(["docker", "run", "img", "--network", "testnet", "keys", "import"])
    assert rc == 0 and calls == [fd.FORK_WSS[1], fd.FORK_WSS[0]]


# 26/12: kenh LOCKED qua han = het han (5CXqB68v: ~89% theo cach cu, that ~50%).
def test_overdue_locked_counts_as_expired():
    rows = good(50) + [ch("LOCKED", age_min=40 + i) for i in range(20)]
    rate, why = fs.judge(rows, NOW)
    assert rate is None and "PAID" in why
    assert all(r["status"] != "timedout" for r in rows)          # khong sua danh sach goc


def test_running_or_settling_locked_is_ignored():
    rows = good(50) + [ch("LOCKED", age_min=20)] * 20 + [ch("LOCKED", age_min=60, status="settling")] * 20
    assert fs.judge(rows, NOW)[0] == 1.0


def test_small_long_sessions_are_not_called_late_before_120_minutes():
    """31/12: phien <= 12 FLOP con khoa o phut 75 van duoc tra 51-68%; phien lon hon thi khong."""
    base = good(50) + [ch("PAID", age_min=400, settled_min=290)]                  # miner nay tung PAID sau 110 phut
    late = lambda age, flop, rows=base: sum(r["status"] == "timedout" for r in fs.expire_overdue(
        rows + [dict(ch("LOCKED", age_min=age), escrow=str(int(flop * 10 ** 18)))], NOW))
    assert [late(100, 3), late(114, 12), late(116, 3), late(100, 24.3), late(74, 24.3)] == [0, 0, 1, 1, 0]
    assert late(60, 3, good(50)) == 1            # miner chi tung tra nhanh: van theo thoi gian lau nhat cua no


def test_overdue_limit_follows_the_miners_longest_paid_channel():
    slow = good(50) + [ch("PAID", age_min=200, settled_min=140)]  # miner nay tung PAID sau 60 phut -> han 65 phut
    late = lambda rows: sum(r["status"] == "timedout" for r in fs.expire_overdue(rows, NOW))
    assert late(slow + [ch("LOCKED", age_min=60)]) == 0
    assert late(slow + [ch("LOCKED", age_min=66)]) == 1
    odd = good(50) + [ch("PAID", age_min=400, settled_min=100)]   # mot kenh la 300 phut -> van kep o 75 phut
    assert late(odd + [ch("LOCKED", age_min=76)]) == 1
    assert late([ch("LOCKED", age_min=60)]) == 0                  # chua co kenh PAID -> dung muc cao nhat
