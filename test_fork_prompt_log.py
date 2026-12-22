import json
import threading

import fork_prompt_log as pl

QS = ["What is a nonce?", 'Explain "finality" in detail.', "Compare two caches."]


def _cap():
    out = []
    return out, lambda m, **k: out.append(m)


def test_logs_only_the_index(tmp_path):
    out, log = _cap()
    run = pl.wrap(lambda cmd, env, t: (0, "ok", ""), QS, log)
    assert run(["docker", "--miner", "5ABCDEFGHIJ", "--prompt", QS[0] + "\n\nctx"], {"PW": "s3cret"}, 5) == (0, "ok", "")
    assert "cau #1 " in out[0] and "nonce" not in out[0] and "s3cret" not in out[0]


def test_finds_prompt_in_env_json_and_work_file(tmp_path):
    assert pl.describe(["node", "x"], {"REQ": json.dumps({"p": QS[1]})}, QS)[0] == [2]
    (tmp_path / "req.json").write_text(json.dumps({"p": QS[2]}), encoding="utf-8")
    (tmp_path / "keystore.json").write_text(QS[0], encoding="utf-8")
    assert pl.describe(["docker", "-v", f"{tmp_path}:/work"], {}, QS)[0] == [3]


def test_keys_import_and_unknown_are_silent():
    out, log = _cap()
    run = pl.wrap(lambda *a: 1, QS, log)
    run(["docker", "keys", "import"], {"K": QS[0]}, 1)
    run(["docker", "ps"], {}, 1)
    assert out == []


def _overlap(monkeypatch, first, second, qs=QS):
    """Chay `first` roi `second` trong luc `first` con dang chay -> (cac lenh CLI nhan, log)."""
    monkeypatch.setattr(pl, "_live", {})
    monkeypatch.setattr(pl, "_used", set())
    out, log = _cap()
    got, gate, inside = [], threading.Event(), threading.Event()

    def once(cmd, env, t):
        got.append((list(cmd), dict(env)))
        if t:
            inside.set()
            gate.wait(5)
        return 0
    run = pl.wrap(once, qs, log)
    th = threading.Thread(target=run, args=(*first, 1))
    th.start()
    inside.wait(5)
    run(*second, 0)
    gate.set()
    th.join()
    return got, out, run


def test_overlapping_duplicate_gets_another_question(monkeypatch):
    got, out, run = _overlap(monkeypatch, (["x", QS[0] + "\n(as of now)"], {}), (["x", QS[0] + "\n(as of now)"], {}))
    assert got[0][0][1] == QS[0] + "\n(as of now)"
    assert got[1][0][1].endswith("\n(as of now)") and pl.find(got[1][0], QS) not in ([1], [])
    assert "TRUNG DE 1 cau -> da doi 1" in out[1]
    run(["x", QS[0]], {}, 0)                       # khong con phien nao chay: giu nguyen
    assert got[2][0] == ["x", QS[0]]


def test_distinct_questions_are_left_alone(monkeypatch):
    got, out, _ = _overlap(monkeypatch, (["x", QS[0]], {"A": "1"}), (["x", QS[2]], {"A": "1"}))
    assert got[1] == (["x", QS[2]], {"A": "1"}) and "TRUNG" not in "".join(out)


def test_duplicate_in_env_json_stays_valid_json(monkeypatch):
    qs = ["Plain one?", 'Say "hi" now.', 'Say "bye" later.']
    for q in qs:
        env = {"REQ": json.dumps({"p": q + " ctx"}), "PW": "k"}
        got, _, _ = _overlap(monkeypatch, (["n"], dict(env)), (["n"], dict(env)), qs)
        p = json.loads(got[1][1]["REQ"])["p"]
        assert p.endswith(" ctx") and p[:-4] in qs and p[:-4] != q and got[1][1]["PW"] == "k"


def test_duplicate_in_work_file(tmp_path, monkeypatch):
    cmds = []
    for n in ("a", "b"):
        (tmp_path / n).mkdir()
        (tmp_path / n / "req.json").write_text(json.dumps({"p": QS[1]}), encoding="utf-8")
        cmds.append((["docker", "-v", f"{tmp_path / n}:/work"], {}))
    _overlap(monkeypatch, *cmds)
    a, b = (json.loads((tmp_path / n / "req.json").read_text(encoding="utf-8"))["p"] for n in "ab")
    assert a == QS[1] and b in QS and b != a


def test_patched_flop_direct_never_overlaps_the_same_question(tmp_path):
    import shutil
    import subprocess
    import sys
    for f in ("fork_patch.py", "flop_direct.py", "agent_cron.py", "flop_agent_claim.py", "fork_prompts.txt",
              "fork_prompt_log.py"):
        shutil.copy(f, tmp_path / f)
    out = subprocess.run([sys.executable, "-X", "utf8", "fork_patch.py"], cwd=tmp_path, capture_output=True, text=True,
                         encoding="utf-8", stdin=subprocess.DEVNULL).stdout
    assert "fork patch: ghi so cau hoi applied" in out
    assert "_run = _fpl.wrap(_run)" in (tmp_path / "flop_direct.py").read_text(encoding="utf-8")
    assert "fork patch: nghi offer cao 5 phut applied" in out
    assert 'wait_until=now + 300, wait_why="escrow below offer"' in (tmp_path / "flop_direct.py").read_text(encoding="utf-8")


def test_logging_error_never_blocks_the_session():
    out, log = _cap()
    run = pl.wrap(lambda *a: "ran", QS, log)
    assert run(["docker", "-v", "/no/such/dir:/work"], {}, 1) == "ran" and "khong do duoc" in out[0]


def test_overlapping_five_question_blocks_are_fully_separated(monkeypatch):
    """22/12 do duoc: moi phien mang 5 cau (moi luot mot cau)."""
    qs = [f"Question number {i:03d}?" for i in range(400)]
    block = json.dumps({"turns": qs[10:15]})
    got, out, _ = _overlap(monkeypatch, (["n", block], {}), (["n", block], {}), qs)
    a, b = (json.loads(c[0][1])["turns"] for c in got)
    assert a == qs[10:15] and len(set(b)) == 5 and not set(a) & set(b) and set(b) <= set(qs)
    assert "#11-15 " in out[0] and "TRUNG DE 5 cau -> da doi 5" in out[1]
