"""25/12: lenh mo kenh hong tren chain (miner het cho) -> miner do nghi 2/6/24 gio."""
import pytest

import fork_strict as fs

NOW = 1_798_140_000_000
A, B = "5HbcKhSi", "5CXqB68v"


def tx(miner, hours, ok=False, method="openChannelWithProfiledOffer", section="computeChannel"):
    return {"section": section, "method": method, "success": ok, "timestamp": NOW - int(hours * 36e5), "params": [{"miner": miner}]}


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setattr(fs, "FAILS_FILE", str(tmp_path / "fails.json"))
    monkeypatch.setattr(fs.time, "sleep", lambda s: None)
    fs._own.update(at=0.0, v={})
    fs._cache.clear()
    yield
    fs._own.update(at=0.0, v={})
    fs._cache.clear()


@pytest.mark.parametrize("ages,banned", [([1.9], True), ([2.1], False), ([5.9, 7], True), ([6.1, 7], False),
                                         ([10, 11, 12], True), ([1.9, 30], True), ([25, 26, 27], False)])
def test_pause_grows_with_failures(ages, banned):
    assert (A in fs.open_fails([tx(A, h) for h in ages], NOW)) is banned


def test_success_other_calls_and_junk_are_ignored():
    rows = [tx(B, 0.1, ok=True), tx(B, 0.1, method="closeChannel"), tx(B, 0.1, section="balances"),
            {"section": "computeChannel", "method": "openChannel", "success": False, "timestamp": NOW, "params": []}, None, {}]
    assert fs.open_fails(rows, NOW) == {}


class R:
    ok = True

    def __init__(self, j): self.j = j

    def json(self): return self.j


@pytest.mark.parametrize("wrap", [lambda x: x, lambda x: {"data": x}])
def test_reads_wallet_transactions_and_caches(wrap):
    calls = []

    def req(url, **kw):
        calls.append(url)
        return R(wrap([tx(A, 0.5)]))
    assert A in fs.own_open_fails(req, NOW / 1000) and A in fs.own_open_fails(req, NOW / 1000 + 30)
    assert len(calls) == 1 and calls[0].endswith(f"/accounts/{fs.WALLET}/transactions")


def test_explorer_error_keeps_last_answer():
    fs._own.update(at=1.0, v={A: "x"})
    assert fs.own_open_fails(lambda *a, **k: R({"error": "503"}), NOW / 1000) == {A: "x"}


def test_explorer_error_in_a_new_run_still_blocks_the_full_miner():
    """25/12 07:55: luot moi, FLOPScan loi -> van phai nho lenh hong cua cac luot truoc."""
    down = lambda *a, **k: R({"error": "503"})
    assert A in fs.own_open_fails(lambda *a, **k: R([tx(A, h) for h in (8, 9, 10)]), NOW / 1000)
    fs._own.update(at=0.0, v={})                                   # tien trinh moi
    assert A in fs.own_open_fails(down, NOW / 1000 + 3600)
    fs._own.update(at=0.0, v={})
    assert fs.own_open_fails(down, NOW / 1000 + 25 * 3600) == {}   # qua 24 gio thi thoi


def test_saved_fails_do_not_count_twice_and_survive_a_broken_file():
    read = lambda *a, **k: R([tx(A, 3)])
    for _ in range(3):
        fs._own.update(at=0.0, v={})
        assert fs.own_open_fails(read, NOW / 1000) == {}           # 1 lenh hong 3 gio truoc: het han nghi 2 gio
    open(fs.FAILS_FILE, "w").write("{hong")
    fs._own.update(at=0.0, v={})
    assert fs.own_open_fails(read, NOW / 1000) == {}


def test_reason_blocks_only_the_failed_miner(monkeypatch):
    monkeypatch.setattr(fs, "fetch", lambda m, get=None: [{}])
    monkeypatch.setattr(fs, "judge", lambda rows, now, *a: (1.0, ""))
    monkeypatch.setattr(fs, "own_open_fails", lambda: {A: "hong"})
    assert fs.reason(A) == "hong" and fs.reason(B) == ""
