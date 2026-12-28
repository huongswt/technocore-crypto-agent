"""22/12: phan quet kenh khoa chi doi lai coc khi coc > phi hoan."""
import json
import time
from decimal import Decimal

import flop_direct as fd

SRC = open("fork_patch.py", encoding="utf-8").read()
CODE = SRC[SRC.index("# --- fork: quet kenh khoa (boc run_step) ---"):SRC.index("run_step = _fork_sweep_wrap(run_step)\n'''")]


def _run(monkeypatch, fee, escrows, pending=()):
    now, asked = int(time.time()), []
    rows = [{"channelId": "0x" + f"{i:064x}", "paymentStatus": "LOCKED", "status": "open", "openedAt": (now - 5 * 3600) * 1000,
             "escrow": str(int(Decimal(e) * 10 ** 18))} for i, e in enumerate(escrows, 1)]
    ns = dict(vars(fd))

    class Resp:
        def read(self):
            return json.dumps({"data": rows}).encode()
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: Resp())
    exec(CODE, ns)
    ns["recover_channels"] = lambda ids, **k: asked.extend(ids) or {}
    monkeypatch.setattr(ns["fg"], "wallet_key", lambda k: object())
    monkeypatch.setattr(ns["fg"], "wallet_address", lambda k: "5x")
    state = {ns["KEY"]: {"pending": list(pending)}}
    ns["_fork_sweep_wrap"](lambda st, **k: {})(state, agent_key="k", now=now, fee_fn=fee, log=lambda *a, **k: None)
    return [int(c, 16) for c in asked], state[ns["KEY"]]["fork_sweep"]


def _fee(mult):
    return lambda: fd.fee_per_mult() * mult


def test_refund_dearer_than_escrow_is_postponed_without_using_a_try(monkeypatch):
    assert _run(monkeypatch, _fee(100), ["0.5", "1.15"]) == ([], {})


def test_only_profitable_channels_are_recovered(monkeypatch):
    asked, sw = _run(monkeypatch, _fee(60), ["0.5", "1.15"])
    assert asked == [2] and len(sw) == 1


def test_unknown_fee_never_spends(monkeypatch):
    def boom():
        raise OSError
    assert _run(monkeypatch, boom, ["5"])[0] == [] and _run(monkeypatch, None, ["5"])[0] == []


def test_many_pending_channels_take_one_note(monkeypatch, capsys):
    """28/12: GitHub giu 10 ghi chu moi buoc; 8 dong pending tung day mat ket qua mo kenh."""
    pending = [{"channel": "0x" + f"{i:064x}", "rec_tries": 1, "error": "x"} for i in range(100, 108)]
    _run(monkeypatch, _fee(100), ["0.5"], pending)
    notes = [x for x in capsys.readouterr().out.splitlines() if x.startswith("::") and "cho lay lai coc" in x]
    assert len(notes) == 1 and "8 kenh" in notes[0]
