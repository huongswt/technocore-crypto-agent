import json

import fork_rank_miners as fr

NOW = 1_800_000_000_000
H = 3600 * 1000


def rows(n, agents, paid=0, gn=100_000, age_h=1):
    out = []
    for i in range(n):
        out.append({"openedAt": NOW - age_h * H - i, "agent": f"A{i % agents}",
                    "paymentStatus": "PAID" if i < paid else "REFUNDED",
                    "aggregateGn": str(gn) if i < paid else None, "escrow": str(10 ** 18)})
    return out


def fake_get(data):
    """get() gia: data[miner] = danh sach kenh (moi, cu); phan trang 200."""
    def get(path, **q):
        d = data.get(q["miner"])
        if d is None:
            return None
        return {"data": d[q["offset"]:q["offset"] + q["limit"]]}
    return get


def test_stats_and_criteria():
    s = fr.stats(rows(1200, 1100, paid=300, gn=240_000))
    assert s["sessions24h"] == 1200 and s["agents24h"] == 1100 and s["paid24h"] == 300
    assert s["gnPerHour"] == 300 * 240_000 // 24
    assert fr.qualifies(s)
    assert not fr.qualifies(fr.stats(rows(999, 999)))                 # < 1000 phien
    assert not fr.qualifies(fr.stats(rows(1500, 1000)))               # 67% agent khac nhau < 80%


def test_old_channels_excluded():
    r = rows(500, 500) + rows(800, 800, age_h=30)
    got = fr.fetch_24h("M", NOW, get=fake_get({"M": r}))
    assert len(got) == 500


def test_rank_sorts_by_gn_and_caps_top(monkeypatch):
    monkeypatch.setattr(fr, "TOP", 2)
    data = {"M1": rows(1100, 1000, paid=10, gn=1), "M2": rows(1100, 1000, paid=10, gn=5),
            "M3": rows(1100, 1000, paid=10, gn=3), "M4": rows(200, 200, paid=200, gn=99)}
    cands = [(m, m.lower() + ".x", "qwen/qwen3-14b") for m in data]
    top, ok = fr.rank(cands, NOW, get=fake_get(data))
    assert ok and [x["address"] for x in top] == ["M2", "M3"]


def test_pad_from_fallback_without_lowering_bar(monkeypatch):
    monkeypatch.setattr(fr, "TOP", 3)
    cands = [("M1", "m1", "s"), ("F1", "f1", "s"), ("F2", "f2", "s")]
    top = [{"address": "M1", "host": "m1", "source": "explorer"}]
    out = fr.pad(top, ["M1", "GONE", "F1", "F2"], cands)
    assert [x["address"] for x in out] == ["M1", "F1", "F2"]
    assert out[1]["source"] == "fallback"


def test_explorer_down_keeps_old_list(monkeypatch, tmp_path):
    out = tmp_path / "p.json"
    out.write_text(json.dumps({"lastOk": 0, "miners": [{"address": "OLD", "host": "old"}]}))
    monkeypatch.setattr(fr, "OUT", str(out))
    monkeypatch.setattr(fr, "pool_candidates", lambda: [("M1", "m1", "qwen/qwen3-14b"), ("M2", "m2", "qwen/qwen3-14b")])
    monkeypatch.setattr(fr, "_get", lambda *a, **k: None)
    monkeypatch.setattr(fr, "fetch_24h", lambda m, now, get=None: None)
    fr.main()
    j = json.loads(out.read_text())
    assert j["miners"][0]["address"] == "OLD" and j.get("lastFail")


def test_due_every_4h():
    t = 1_800_000_000
    assert fr.due({}, t)
    assert not fr.due({"lastOk": t}, t + 3600)
    assert fr.due({"lastOk": t}, t + 4 * 3600)


def test_candidates_skip_small_and_32b(tmp_path):
    p = tmp_path / "pool.txt"
    p.write_text("# x\nA a.x\nB b.x\nC c.x\nD d.x\n")
    models = {"a.x": "qwen/qwen3-14b", "b.x": "qwen/qwen3-4b", "c.x": "qwen/qwen3-32b", "d.x": ""}
    got = fr.pool_candidates(str(p), probe=lambda h: models[h])
    assert [x[0] for x in got] == ["A"]


def test_picker_reads_preferred_order(tmp_path):
    import fork_pick_miners as fp
    p = tmp_path / "pref.json"
    p.write_text(json.dumps({"miners": [{"address": "X"}, {"address": "Y"}]}))
    assert fp.preferred(str(p)) == {"X": 0, "Y": 1}
    assert fp.preferred(str(tmp_path / "missing.json")) == {}


def test_picker_outputs_prefer_for_top20(tmp_path, monkeypatch):
    import fork_pick_miners as fp
    src = open(fp.__file__, encoding="utf-8").read()
    assert 'f.write("prefer=" + ",".join(top_ok)' in src
    wf = open(".github/workflows/agent_cron.yml", encoding="utf-8").read()
    assert "vars.FLOP_DIRECT_PREFER_MINERS || steps.pick.outputs.prefer" in wf


def test_high_capacity_group_needs_14b_cap_and_paid_rate(monkeypatch):
    """Chu vi 22/12: miner 14B cap cao, PAID cao vao nhom uu tien du chua du 1000 phien."""
    import fork_strict

    def mk(cap, paid, model=fork_strict.MODEL_14B, n=60):
        r = rows(n, n, paid=paid)
        for x in r:
            x.update(modelHash=model, capGflopsPerSec=cap, updatedAt=x["openedAt"])
        return r
    data = {"FAST": mk(20000, 60), "FASTER_LOWPAID": mk(30000, 42), "SLOW": mk(5000, 60), "FAILS": mk(30000, 20),
            "OTHER": mk(30000, 60, model="0x" + "1" * 64)}
    data["PRICEY"] = [dict(x, escrow=str(10 * 10 ** 18)) for x in mk(30000, 60)]      # chi nhan coc 10 FLOP
    top, ok = fr.rank([(m, m.lower(), "qwen/qwen3-14b") for m in data], NOW, get=fake_get(data))
    assert ok and top == []
    got = [x["address"] for x in fr.HICAP]
    assert got == ["FAST", "FASTER_LOWPAID"]               # 100% truoc 84%; cham / PAID thap / model khac bi loai


def test_reads_every_page_when_explorer_caps_at_100():
    data = {"M": rows(950, 900)}
    seen = []

    def get(path, **q):
        seen.append(q["offset"])
        return {"data": data["M"][q["offset"]:q["offset"] + min(100, q["limit"])]}
    assert len(fr.fetch_24h("M", NOW, get=get)) == 950 and seen[:3] == [0, 100, 200]


def test_high_capacity_miner_passes_without_public_offer(monkeypatch):
    """22/12: hop thu offer loi khong duoc loai oan nhom cong suat cao; miner thuong van can offer."""
    import fork_pick_miners as fp

    class R:
        def json(self):
            return {"ready": True, "model_identity": {"registry_model": "Qwen/Qwen3-14B"}}
    monkeypatch.setattr(fp.requests, "post", lambda *a, **k: R())
    monkeypatch.setattr(fp, "hicap", lambda: {"HI"})
    for feed in ("", "https://feed.example"):
        monkeypatch.setattr(fp, "offer_feed", lambda feed=feed: feed)
        monkeypatch.setattr(fp, "get", lambda *a, **k: {"data": []})
        assert fp.live("HI", "h") == "qwen/qwen3-14b" and fp.live("LO", "h") is None
