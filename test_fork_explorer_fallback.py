import json
import time

import pytest
import requests

import fork_pick_miners as fp
import fork_strict as fs

GOOD = "5Da2G4RfWwodXzgTrNQZcPBfxYfvmrv9dXTeD7nLj9vW7iKp"
H14 = "0x4f8fcb1427199f8eaeaab751b6df123366a5792d021a695223c2c78e9e2634ce"


class R:
    def __init__(self, code=200, body=None):
        self.status_code, self.ok, self._b = code, code < 400, body

    def json(self):
        if isinstance(self._b, Exception):
            raise self._b
        return self._b


@pytest.fixture(autouse=True)
def reset():
    fs.STATS.update(tries=0, waited=0.0, ok=None, errors=[])
    fs._UP.clear()


def test_retry_12_times_10s_timeout_5s_gap_then_none():
    calls, sleeps = [], []

    def req(url, params=None, timeout=None):
        calls.append(timeout)
        raise requests.Timeout()
    assert fs.get_retry("u", req=req, sleep=sleeps.append, log=lambda m: None) is None
    assert calls == [10] * 12 and sleeps == [5] * 11
    assert fs.STATS["tries"] == 12 and fs.STATS["ok"] is False and fs.STATS["errors"][0] == "timeout 10 s"


def test_retry_stops_on_first_valid_and_skips_bad_data():
    seq = [R(503), R(200, {"x": 1}), R(200, ValueError("bad json")), R(200, {"data": []}), R(200, {"data": [1]})]

    def req(url, params=None, timeout=None):
        return seq.pop(0)
    sleeps = []
    assert fs.get_retry("u", req=req, sleep=sleeps.append, log=lambda m: None) == {"data": []}
    assert fs.STATS["tries"] == 4 and len(sleeps) == 3
    assert fs.STATS["errors"] == ["HTTP 503", "du lieu khong hop le", "ValueError"]


def test_reason_allows_fallback_verified_miner_only(monkeypatch):
    fs._cache.clear()
    monkeypatch.setenv("FORK_STRICT_FALLBACK_OK", f"{GOOD}, ")
    assert fs.reason(GOOD, get=lambda url, **q: None) == ""
    assert fs.reason("5OTHER", get=lambda url, **q: None) == "khong doc duoc explorer"


def snap(age_h=1, **m):
    row = {"address": GOOD, "host": "antju5.5-am.fr", "source": "explorer", "gnPerHour": 9}
    row.update(m)
    return {"lastOk": 1_000_000 - age_h * 3600, "miners": [row]}


POOL = [f"{GOOD} antju5.5-am.fr"]


def test_fallback_picks_verified_miner():
    got = fp.fallback_pick(POOL, snap=snap(), mesh={}, live_fn=lambda a, h: "qwen/qwen3-14b", now=1_000_000)
    assert [e for _, _, e in got] == [f"{GOOD} https://antju5.5-am.fr qwen/qwen3-14b {H14}"]


def test_fallback_refuses_stale_history_or_failed_live_check():
    assert fp.fallback_pick(POOL, snap=snap(age_h=25), mesh={}, live_fn=lambda a, h: "qwen/qwen3-14b", now=1_000_000) == []
    assert fp.fallback_pick(POOL, snap=snap(), mesh={}, live_fn=lambda a, h: None, now=1_000_000) == []        # offer/endpoint
    assert fp.fallback_pick(POOL, snap=snap(), mesh={}, live_fn=lambda a, h: "qwen/qwen3-4b", now=1_000_000) == []
    assert fp.fallback_pick(POOL, snap=snap(source="fallback"), mesh={}, live_fn=lambda a, h: "qwen/qwen3-14b", now=1_000_000) == []


def test_fallback_uses_flopmesh_state_and_model_match():
    mesh = {GOOD: {"endpoint": "https://antju5.5-am.fr", "model": "qwen/qwen3-14b", "ready": True, "slots": 0, "latency": 5, "minEscrow": 1}}
    live = lambda a, h: "qwen/qwen3-14b"
    assert fp.fallback_pick(POOL, snap=snap(), mesh=mesh, live_fn=live, now=1_000_000) == []                  # het cho
    mesh[GOOD]["slots"], mesh[GOOD]["model"] = 2, "qwen/qwen3-8b"
    assert fp.fallback_pick(POOL, snap=snap(), mesh=mesh, live_fn=live, now=1_000_000) == []                  # model lech
    mesh[GOOD]["model"] = "qwen/qwen3-14b"
    assert len(fp.fallback_pick(POOL, snap=snap(), mesh=mesh, live_fn=live, now=1_000_000)) == 1


def test_norm_ss58_and_flopmesh_parse():
    assert fp.norm_ss58(f" {GOOD} ") == GOOD and fp.norm_ss58("0xabc") == ""
    body = {"data": [{"miner": GOOD, "endpoint": "https://m30.flopmesh.com/", "model": "Qwen/Qwen3-14B", "ready": True,
                      "capacity_free_slots": 3, "latencyMs": 800, "minEscrowFlop": "0.85"},
                     {"miner": "bad", "endpoint": "https://x"}, {"miner": GOOD[:-1] + "Z", "endpoint": "http://x"}]}
    got = fp.flopmesh_miners(get_json=lambda u: body)
    assert list(got) == [GOOD] and got[GOOD]["endpoint"] == "https://m30.flopmesh.com" and got[GOOD]["model"] == "qwen/qwen3-14b"
    assert fp.flopmesh_miners(get_json=lambda u: (_ for _ in ()).throw(ValueError())) == {}


def test_workflow_long_channel_settings():
    """Chu vi 24/12 'nang len 8 luot': coc theo miner (tran 1.15), toi da 8 luot; thoi han giu 1200 khoi (tran cua offer)."""
    wf = open(".github/workflows/agent_cron.yml", encoding="utf-8").read()
    al = open(".github/workflows/miner_autolist.yml", encoding="utf-8").read()
    for f in (wf, al):
        assert "FLOP_DIRECT_ESCROW_FROM_OFFER: ${{ vars.FORK_ESCROW_FROM_OFFER || 'on' }}" in f
        assert "FLOP_DIRECT_MAX_FLOP: ${{ vars.FORK_ESCROW_FIXED || '1.15' }}" in f
        assert "FLOP_DIRECT_TURNS: ${{ vars.FORK_TURNS || '8' }}" in f
        assert "FLOP_DIRECT_MAX_DURATION_SEC: ${{ vars.FLOP_DIRECT_MAX_DURATION_SEC || '1200' }}" in f
    # 27/12 chu vi: 30 luot o miner khoa dai; job autolist chi co 50 phut nen giu 2600
    assert "FLOP_DIRECT_TIMEOUT_SEC: ${{ vars.FORK_TIMEOUT_SEC || '3650' }}" in wf
    assert "FLOP_DIRECT_TIMEOUT_SEC: ${{ vars.FORK_TIMEOUT_SEC || '2600' }}" in al
    assert "FLOP_DIRECT_FAST_TURNS: ${{ vars.FLOP_DIRECT_FAST_TURNS || 'long30' }}" in wf
    assert "FLOP_DIRECT_RUN_BUDGET_SEC: ${{ vars.FORK_RUN_BUDGET_SEC || '6300' }}" in wf and "timeout-minutes: 120" in wf
    assert 'FORK_MIN_SESSION: "0.1"' in wf
    assert "FORK_STRICT_FALLBACK_OK: ${{ steps.pick.outputs.fallback_ok }}" in wf


def test_normal_pick_also_marks_verified_miners_for_pre_session_check():
    src = open(fp.__file__, encoding="utf-8").read()
    i = src.index('f.write("miners=" + "; ".join(e for _, _, e in got[:TOP])')
    assert 'f.write("fallback_ok="' in src[i:i + 600]


def test_score_keeps_top20_miner_when_flopscan_fails(monkeypatch):
    fp._SNAP.clear(); fp.SNAP_ONLY.clear()
    monkeypatch.setattr(fp, "live", lambda a, h, **k: "qwen/qwen3-14b")
    monkeypatch.setattr(fp.fork_strict, "fetch", lambda *a, **k: None)
    monkeypatch.setattr(fp, "snapshot_rank", lambda now=None: {GOOD: 0})
    got = fp.score(f"{GOOD} antju5.5-am.fr")
    assert got and got[2].startswith(GOOD) and got[0] < 0.85 and GOOD in fp.SNAP_ONLY
    monkeypatch.setattr(fp, "snapshot_rank", lambda now=None: {})
    assert fp.score(f"{GOOD} antju5.5-am.fr") is None


def test_offer_feed_falls_back_to_flopmesh_mirror(monkeypatch):
    class R:
        def __init__(self, ok, data): self.ok, self._d = ok, data
        def json(self): return {"data": self._d}
    calls = []
    def fake_get(url, params=None, timeout=None):
        calls.append(url)
        return R(False, []) if "mailbox" in url else R(True, [{"offer": {"miner": GOOD}, "minerSignature": "0x1"}])
    fp._FEED.clear(); monkeypatch.setattr(fp.requests, "get", fake_get)
    assert fp.offer_feed() == "https://flopmesh.com"
    fp._FEED.clear()
    monkeypatch.setattr(fp.requests, "get", lambda url, params=None, timeout=None: R(True, [{"x": 1}]))
    assert fp.offer_feed() == "https://mailbox.testnet.flop.network"
    fp._FEED.clear()


def test_workflow_passes_offer_feed_to_agent():
    wf = open(".github/workflows/agent_cron.yml", encoding="utf-8").read()
    assert "vars.FLOP_DIRECT_OFFER_INDEXER_URL || steps.pick.outputs.offer_feed" in wf


def test_score_records_median_cap(monkeypatch):
    fp.CAP.clear()
    monkeypatch.setattr(fp, "live", lambda a, h, **k: "qwen/qwen3-14b")
    now = time.time() * 1000
    rows = [{"capGflopsPerSec": c, "paymentStatus": "PAID", "openedAt": now - i * 60000, "settledAt": now - i * 60000,
             "modelHash": fp.fork_strict.MODEL_14B} for i, c in enumerate([14000, 15000, 0, 13000] * 15)]
    monkeypatch.setattr(fp.fork_strict, "fetch", lambda *a, **k: rows)
    monkeypatch.setattr(fp.fork_strict, "judge", lambda r, n, **k: (0.95, ""))
    monkeypatch.setattr(fp.fork_strict, "top_tier", lambda r, n: True)
    got = fp.score(f"{GOOD} m1.example")
    assert got and fp.CAP[GOOD] == 14000 and fp.CAP[GOOD] >= fp.HIGH_CAP


def test_snapshot_skips_low_paid_miners(tmp_path, monkeypatch):
    import json as _j, os as _os
    snap = {"lastOk": time.time(), "miners": [
        {"address": "A", "source": "explorer", "paid24h": 900, "sessions24h": 1500},
        {"address": "B", "source": "explorer", "paid24h": 200, "sessions24h": 1100}]}
    real_open = open
    monkeypatch.setattr("builtins.open", lambda p, *a, **k: real_open(tmp_path / "s.json", *a, **k)
                        if str(p).endswith("fork_prefer_miners.json") else real_open(p, *a, **k))
    (tmp_path / "s.json").write_text(_j.dumps(snap), encoding="utf-8")
    fp._SNAP.clear()
    try:
        assert fp.snapshot_rank() == {"A": 0}
    finally:
        fp._SNAP.clear()


def test_score_records_median_gn_of_paid(monkeypatch):
    fp.GN.clear()
    monkeypatch.setattr(fp, "live", lambda a, h, **k: "qwen/qwen3-14b")
    now = time.time() * 1000
    rows = [{"capGflopsPerSec": 14000, "paymentStatus": "PAID" if i % 3 else "REFUNDED", "aggregateGn": g,
             "openedAt": now - i * 60000, "settledAt": now - i * 60000, "modelHash": fp.fork_strict.MODEL_14B}
            for i, g in enumerate([5_400_000, 3_100_000, 5_300_000] * 20)]
    monkeypatch.setattr(fp.fork_strict, "fetch", lambda *a, **k: rows)
    monkeypatch.setattr(fp.fork_strict, "judge", lambda r, n, **k: (0.95, ""))
    monkeypatch.setattr(fp.fork_strict, "top_tier", lambda r, n: True)
    assert fp.score(f"{GOOD} m1.example")
    assert fp.GN[GOOD] == 5_300_000
