import fork_fee_mode as f
from test_flop_direct import env  # noqa: F401

NOW = 1_800_000_000_000


def ch(min_ago, st="LOCKED"):
    return {"openedAt": NOW - min_ago * 60_000, "paymentStatus": st}


def test_four_failed_recent_trips():
    rows = [ch(10), ch(40), ch(43), ch(75)]   # moi nhat 10 phut (LOCKED <25' -> chua tinh hong)
    assert f.breaker(rows, NOW) == ""
    rows = [ch(30), ch(40), ch(43, "REFUNDED"), ch(75)]
    assert "tam dung" in f.breaker(rows, NOW)


def test_any_paid_does_not_trip():
    rows = [ch(30), ch(40), ch(43), ch(75), ch(100, "PAID")]
    assert f.breaker(rows, NOW) == ""


def test_pause_expires():
    rows = [ch(70), ch(80), ch(90), ch(100)]
    assert f.breaker(rows, NOW) == ""


def test_too_few_channels():
    assert f.breaker([ch(30), ch(40), ch(50)], NOW) == ""


def test_explorer_error_does_not_trip(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(f.requests, "get", boom)
    assert f.breaker_check() == ""


def _patched_core(tmp_path):
    import importlib.util, shutil, subprocess, sys
    for p in ("fork_patch.py", "flop_direct.py", "agent_cron.py", "fork_prompts.txt", "flop_agent_claim.py"):
        try:
            shutil.copy(p, tmp_path / p)
        except FileNotFoundError:
            pass
    out = subprocess.run([sys.executable, "-X", "utf8", "fork_patch.py"], cwd=tmp_path, capture_output=True,
                         text=True, encoding="utf-8", stdin=subprocess.DEVNULL).stdout
    spec = importlib.util.spec_from_file_location("fd_brk", tmp_path / "flop_direct.py")
    fd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fd)
    return fd, out


def test_core_breaker_holds_60_minutes_without_doubling(tmp_path):
    fd, out = _patched_core(tmp_path)
    assert "fork patch: cau dao loi 60 phut applied" in out
    now, g = 1_800_000_000, {}
    for n in range(8):
        fd.breaker_fail(g, f"miner{n}", "Transaction outcome unconfirmed (Timeout)", now)
    for t in (now, now + 4000, now + 8000):
        assert fd.breaker_check(g, t, log=lambda *a: None) and g["wait_until"] == t + 3600
        fd.breaker_fail(g, "x", "loi nua", t)


def test_old_six_hour_hold_is_released_but_a_60_minute_one_is_kept(tmp_path, monkeypatch, env):
    import urllib.request
    import requests
    import test_flop_direct as t
    fd, _ = _patched_core(tmp_path)

    def offline(*a, **k):
        raise OSError("offline")
    monkeypatch.setattr(urllib.request, "urlopen", offline)
    monkeypatch.setattr(requests, "get", offline)
    monkeypatch.setattr("time.sleep", lambda s: None)
    fd.HUNT_SEC = -1                    # khong san offer lai trong test (cho that toi 15 phut)
    monkeypatch.setattr(t, "fd", fd)

    def run(wait, why, last=""):
        st = {fd.KEY: {"wait_until": t.NOW + wait, "wait_why": why, "fail_run": {"n": 10, "tripped_n": 10, "last": last}, "image": fd._env("FLOP_DIRECT_IMAGE") or fd.DEFAULT_IMAGE}}
        r = t.step(st, t.MultiCLI())
        return r["outcome"], st[fd.KEY].get("wait_why")
    assert run(5 * 3600, "fail breaker")[0] != "backoff"
    assert run(3000, "fail breaker") == ("backoff", "fail breaker")
    assert run(5 * 3600, "CLI too old for chain runtime")[0] == "backoff"
    # 24/12: chuoi loi da duoc mot phien thanh cong xoa ma lan nghi con sot -> go
    st = {fd.KEY: {"wait_until": t.NOW + 3000, "wait_why": "fail breaker", "image": fd._env("FLOP_DIRECT_IMAGE") or fd.DEFAULT_IMAGE}}
    assert t.step(st, t.MultiCLI())["outcome"] != "backoff"
    # 24/12: nghi oan vi miner chua san sang -> go; nghi vi loi that -> giu
    assert run(3000, "fail breaker", "miner has no valid ready info proof for its pinned identity")[0] != "backoff"
    assert run(3000, "fail breaker", "Transaction outcome unconfirmed (Dropped)") == ("backoff", "fail breaker")


def test_miner_not_ready_is_not_counted_but_real_failures_are(tmp_path):
    fd, out = _patched_core(tmp_path)
    assert "fork patch: cau dao bo qua miner chua san sang applied" in out
    now, g = 1_800_000_000, {"fail_run": {"n": 9, "tripped_n": 9, "miners": ["a", "b"], "last": "Dropped"}}
    fd.breaker_fail(g, "c", "miner has no valid ready info proof for its pinned identity", now)
    assert g["fail_run"]["n"] == 9 and not fd.breaker_check(g, now, log=lambda *a: None)
    fd.breaker_fail(g, "d", "Transaction outcome unconfirmed (Dropped)", now)
    assert fd.breaker_check(g, now, log=lambda *a: None) and g["wait_until"] == now + 3600


def test_success_releases_the_breaker_hold_but_not_other_holds(tmp_path):
    """24/12 09:26: lenh mo thu hai Timeout trong luc kenh dau dang chay tot."""
    fd, out = _patched_core(tmp_path)
    assert "fork patch: thanh cong thi go cau dao applied" in out
    now, g = 1_800_000_000, {"fail_run": {"n": 10, "tripped_n": 10, "miners": ["a", "b"]}}
    fd.breaker_fail(g, "c", "Transaction outcome unconfirmed (Timeout)", now)
    assert fd.breaker_check(g, now, log=lambda *a: None) and g["wait_until"] == now + 3600
    fd.breaker_ok(g)
    assert not {"fail_run", "wait_until", "wait_why"} & set(g)
    g = {"wait_until": now + 60, "wait_why": "rpc unreachable"}
    fd.breaker_ok(g)
    assert g["wait_until"] == now + 60


def test_offer_escrow_floor_patch_applies(tmp_path):
    _, out = _patched_core(tmp_path)
    assert "fork patch: san coc 0.5 applied" in out
