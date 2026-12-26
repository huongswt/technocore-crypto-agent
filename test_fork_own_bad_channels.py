"""26/12: miner vua lam hong kenh cua vi -> bi chan ca o buoc kiem cuoi (reason), khong chi o buoc chon danh sach."""
import pytest

import fork_pick_miners as p
import fork_strict as fs

NOW = 1_798_140_000_000
A = "5CXqB68v"


def ch(miner, hours, pay="LOCKED", agent=fs.WALLET):
    return {"miner": miner, "agent": agent, "paymentStatus": pay, "status": "open" if pay == "LOCKED" else "settled",
            "openedAt": NOW - int(hours * 36e5)}


class R:
    ok = True

    def __init__(self, j): self.j = j

    def json(self): return self.j


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    def reset():
        fs._chan.update(at=0.0, v=set())
        fs._cache.clear()
    reset()
    monkeypatch.setattr(fs.time, "time", lambda: NOW / 1000)
    monkeypatch.setattr(fs.time, "sleep", lambda s: None)
    monkeypatch.setattr(fs, "own_open_fails", lambda *a, **k: {})
    monkeypatch.setattr(fs, "judge", lambda *a, **k: (0.95, ""))
    monkeypatch.setattr(fs, "size_reason", lambda rows: "")
    yield
    reset()


def test_picker_and_last_check_share_one_rule():
    assert p.failed_for_us is fs.failed_for_us and p.BAN_H == fs.BAN_H == 6


@pytest.mark.parametrize("rows,stopped", [
    ([ch(A, 2.2)], True), ([ch(A, 0.5)], False), ([ch(A, 7)], False), ([ch(A, 2, "PAID")], False),
    ([ch(A, 7), ch(A, 10, "REFUNDED")], True), ([ch("5other", 2)], False)])
def test_last_check_stops_a_miner_that_failed_this_wallet(monkeypatch, rows, stopped):
    monkeypatch.setattr(fs, "fetch", lambda *a, **k: [ch(A, 1, "PAID", "5khac")])
    monkeypatch.setattr(fs.requests, "get", lambda *a, **k: R({"data": rows}))
    assert bool(fs.reason(A)) is stopped


def test_unreadable_wallet_list_uses_the_miners_own_rows_and_the_last_answer(monkeypatch):
    def down(*a, **k):
        raise fs.requests.ConnectionError
    monkeypatch.setattr(fs.requests, "get", down)
    monkeypatch.setattr(fs, "fetch", lambda *a, **k: [ch(A, 2)])
    assert fs.reason(A)
    monkeypatch.setattr(fs, "fetch", lambda *a, **k: [ch(A, 2, agent="5khac")])
    fs._cache.clear()
    assert fs.reason(A) == ""
    fs._chan.update(at=0.0, v={A})
    fs._cache.clear()
    assert fs.reason(A)
