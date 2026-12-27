"""25/12: kiem chain truoc khi mo -> khong mat phi vi offer da bi dung / miner het cho."""
import pytest

import fork_chain_check as c

M = "5FyAmnRtKMkfrhm69udPMK7ZeEMuuryXuiXJ55QohiztMfZZ"


def row(n):
    return {"offer": {"miner": M, "nonce": str(n), "minEscrow": "5"}}


def res(live, dead=0):
    n = live + dead
    h = bytes([n << 2]) if n < 64 else ((n << 2) | 1).to_bytes(2, "little")
    return "0x" + (h + b"".join(b"\1" * 32 + (9).to_bytes(8, "little") + u.to_bytes(4, "little") for u in [200] * live + [99] * dead)).hex()


@pytest.fixture(autouse=True)
def fresh():
    c._head.update(at=0.0, n=0)
    yield
    c._head.update(at=0.0, n=0)


def u64(n):
    return "0x" + n.to_bytes(8, "little").hex() if n else None


def chain(used=(), reserved="0x00", cap=0, rate=0):
    extra = {"0x" + c.twox("HwCalibration").hex() + c.CAP + c._b128(c._pub(M)).hex(): u64(cap),
             c.key("MinerCapacityReservationRate", c._pub(M)): u64(rate)}

    def call(m, p):
        if m == "chain_getHeader":
            return {"number": "0x64"}
        u = {c.key("UsedOfferNonces", c._pub(M), n.to_bytes(8, "little")) for n in used}
        return [{"changes": [[k, "0x01" if k in u else reserved if k == c.key("MinerCapacityReservations", c._pub(M)) else extra.get(k)] for k in p[0]]}]
    return call


def test_storage_prefix_matches_substrate():
    assert c.twox("System").hex() == "26aa394eea5630e07c48ae0c9558cef7"
    assert c.twox("Account").hex() == "b99d880ec681799c0cf30e8886371da9"
    assert c.xxh64(b"a" * 40) == c._xxh64_long(b"a" * 40, 0)


def test_used_offer_is_dropped():
    big = 7085045496275026182
    assert c.usable(M, [row(1), row(big)], chain(used=[big])) == [row(1)]
    assert c.usable(M, [row(big)], chain(used=[big])) == []


@pytest.mark.parametrize("live,dead,ok", [(0, 0, True), (30, 0, True), (31, 0, False), (32, 0, False), (20, 12, True)])
def test_full_miner_is_dropped_and_expired_rows_do_not_count(live, dead, ok):
    assert bool(c.usable(M, [row(1)], chain(reserved=res(live, dead)))) is ok


@pytest.mark.parametrize("cap,live,ok", [(144, 14, True), (144, 15, False), (180, 18, True), (180, 20, False), (289, 30, True)])
def test_slots_come_from_the_miners_own_capacity(cap, live, ok):
    # 26/12: 5HbcKhSi chi co 20 cho (238704 / 11935), kin 20/20 ma ban cu tuong con 12 -> mat 1,32 FLOP phi. Muc giu = 9 trong res().
    assert bool(c.usable(M, [row(1)], chain(reserved=res(live, 3), cap=cap, rate=9))) is ok


def test_no_answer_or_new_layout_keeps_the_old_behaviour():
    def boom(m, p):
        raise OSError
    for call in (lambda m, p: None, boom, chain(reserved="0x04ff")):
        assert c.usable(M, [row(1)], call) == [row(1)]
    assert c.usable(M, [], boom) == [] and c.usable(M, None, boom) is None


def test_core_gets_the_checked_reader(monkeypatch):
    import flop_direct as fd
    src = open("fork_patch.py", encoding="utf-8").read()
    ns = dict(vars(fd))
    exec(src[src.index("# --- fork: cho offer (boc run_step) ---"):src.index("run_step = _fork_offer_wrap(run_step)\n'''")], ns)
    monkeypatch.setenv("FLOP_DIRECT_MINERS", "")
    monkeypatch.setattr(c, "rpc", chain(used=[1]))
    monkeypatch.setattr(c.usable, "__defaults__", (chain(used=[1]), print))
    seen = []
    ns["_fork_offer_wrap"](lambda st, **k: seen.append(k["offers_fn"](M, "0x")))({}, offers_fn=lambda m, h: [row(1), row(2)], now=1000)
    assert seen == [[row(2)]]


def test_offers_above_the_owner_cap_never_reach_the_core(monkeypatch):
    import fork_chain_check as fc
    row = lambda v: {"offer": {"minEscrow": str(int(v * 100) * 10 ** 16)}}
    odd = {"offer": {}}
    monkeypatch.setattr(fc, "usable", lambda m, rows: rows)
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "1.15")
    assert fc.wrap(lambda m: [row(2), row(1.15), row(0.5), odd])("5x") == [row(1.15), row(0.5), odd]
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "")
    assert fc.wrap(lambda m: [row(2)])("5x") == [row(2)]
