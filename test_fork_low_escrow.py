"""Chu vi 24/12: uu tien mo phien voi miner coc thap."""
import fork_pick_miners as p


def _x(a, rate=0.95, slug="qwen/qwen3-14b"):
    return rate, 0, f"{a} https://{a}.test {slug} 0x"


def _order(monkeypatch, esc, cap, gn, pref=None):
    monkeypatch.setattr(p, "ESC", esc)
    monkeypatch.setattr(p, "CAP", cap)
    monkeypatch.setattr(p, "GN", gn)
    return [x[2].split()[0] for x in sorted((_x(a) for a in cap), key=lambda x: p.order_key(x, pref or {}))]


def test_low_escrow_first_even_if_other_has_more_gn_or_is_preferred(monkeypatch):
    got = _order(monkeypatch, {"a": 1.15, "b": 0.45, "c": 1.0}, dict(a=20000, b=15000, c=20000), dict(a=9e6, b=3e6, c=5e6), {"a": 0})
    assert got == ["b", "c", "a"]


def test_quality_tier_still_wins_and_unknown_offer_goes_last(monkeypatch):
    got = _order(monkeypatch, {"weak": 0.1, "ok": 1.15}, dict(weak=5000, ok=15000, unknown=20000), {})
    assert got == ["ok", "unknown", "weak"]


def test_tiny_difference_does_not_beat_gn(monkeypatch):
    assert _order(monkeypatch, {"a": 0.51, "b": 0.49}, dict(a=15000, b=15000), dict(a=9e6, b=2e6)) == ["a", "b"]


def test_live_records_lowest_offer(monkeypatch):
    class R:
        def json(self): return {"ready": True, "model_identity": {"registry_model": "qwen/qwen3-14b"}}
    monkeypatch.setattr(p, "ESC", {})
    monkeypatch.setattr(p.requests, "post", lambda *a, **k: R())
    monkeypatch.setattr(p, "offer_feed", lambda: "https://x")
    monkeypatch.setattr(p, "get", lambda *a, **k: {"data": [
        {"offer": {"miner": "m", "minEscrow": str(int(v * 1e18))}, "minerSignature": "0x"} for v in (10, 0.45)]})
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "1.15")
    assert p.live("m", "h") == "qwen/qwen3-14b" and p.ESC == {"m": 0.45}
