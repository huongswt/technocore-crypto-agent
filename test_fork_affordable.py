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


def test_patch_still_applies_when_optional_anchor_is_missing(tmp_path):
    import shutil, subprocess, sys
    for f in ("fork_patch.py", "agent_cron.py", "fork_prompts.txt", "flop_agent_claim.py"):
        shutil.copy(f, tmp_path / f)
    src = open("flop_direct.py", encoding="utf-8").read()
    src = src.replace('if squeezed and limiter == "combined":', 'if limiter == "combined" and squeezed:')
    (tmp_path / "flop_direct.py").write_text(src, encoding="utf-8")
    out = subprocess.run([sys.executable, "-X", "utf8", "fork_patch.py"], cwd=tmp_path, capture_output=True, text=True,
                         encoding="utf-8", stdin=subprocess.DEVNULL).stdout
    assert "fork patch: vi it thi thu miner re hon applied" in out
    assert "dear[m[" in (tmp_path / "flop_direct.py").read_text(encoding="utf-8")
