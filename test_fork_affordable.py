"""24/12: vi 7.14 FLOP chi du coc ~0.6; miner doi 1.0 dung dau lam loi dung ca luot du co miner 0.5 dat luat phia sau."""
from decimal import Decimal

import fork_fee_mode as fm
import fork_pick_miners as p


def _got(*names):
    return [(0.9, 0, f"{a} https://{a}.x qwen/qwen3-14b 0x0") for a in names]


def _names(got):
    return [x[2].split()[0] for x in got]


def test_affordable_miners_move_first_and_nobody_is_dropped(monkeypatch):
    monkeypatch.setattr(p, "ESC", {"a": 1.0, "b": 0.5, "d": 0.1, "e": 1.15})
    assert _names(p.affordable_first(_got("a", "b", "c", "d", "e"), 0.61)) == ["b", "d", "c", "a", "e"]


def test_order_kept_when_rich_unknown_or_nobody_affordable(monkeypatch):
    monkeypatch.setattr(p, "ESC", {"a": 1.0, "b": 0.5})
    got = _got("a", "b")
    assert p.affordable_first(got, 5.0) == got
    assert p.affordable_first(got, None) == got
    assert p.affordable_first(got, 0.3) == got            # san coc 0.5


def test_budget_keeps_five_flop(monkeypatch):
    monkeypatch.delenv("FLOP_DIRECT_OPEN_TIP", raising=False)
    monkeypatch.setattr(fm, "read_mult", lambda: Decimal(100))
    monkeypatch.setattr(fm, "read_balance", lambda: Decimal("7.14"))
    b = p.escrow_budget()
    assert 0.5 <= b < 7.14 - 5 - 1.17 - 0.15 + 1e-9
    monkeypatch.setattr(fm, "read_balance", lambda: None)
    assert p.escrow_budget() is None
