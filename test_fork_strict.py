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


def test_rate_60_with_old_failures_passes():   # 18/12: luat noi theo vi top
    rows = good(30) + [ch("REFUNDED", age_min=500 + i) for i in range(20)]
    assert fs.judge(rows, NOW)[0] == 0.6


def test_exactly_90_with_old_failures_passes():
    rows = good(45) + [ch("REFUNDED", age_min=500 + i) for i in range(5)]   # 45/50, loi o xa
    assert fs.judge(rows, NOW)[0] == 0.9


def test_three_recent_failures_allowed_four_rejected():
    rows = good(48)
    rows += [ch("REFUNDED", age_min=29.1), ch("REFUNDED", age_min=29.2), ch("REFUNDED", age_min=29.25)]   # 3 kenh hong moi nhat
    assert fs.judge(rows, NOW)[0] is not None
    rows.append(ch("REFUNDED", age_min=29.3))   # kenh hong thu 4 trong 5 kenh gan nhat
    rate, why = fs.judge(rows, NOW)
    assert rate is None and "het han" in why


def test_failures_beyond_window_ignored():
    rows = good(50) + [ch("REFUNDED", age_min=900 + i) for i in range(40)]
    assert fs.judge(rows, NOW)[0] == 1.0


def test_open_channels_do_not_count():
    rows = [ch("LOCKED", age_min=2)] * 30 + good(50)
    assert fs.judge(rows, NOW)[0] == 1.0


def test_no_paid_in_last_hour_rejected():
    rows = [ch("PAID", age_min=200 + i, settled_min=70 + i) for i in range(50)]
    rate, why = fs.judge(rows, NOW)
    assert rate is None and "60 phut" in why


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
