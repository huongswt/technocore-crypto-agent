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
    assert "cau #1 " in out[0] and "5ABCDEFG" in out[0] and "nonce" not in out[0] and "s3cret" not in out[0]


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


def test_flags_overlapping_duplicates_only():
    out, log = _cap()
    gate, inside = threading.Event(), threading.Event()

    def once(cmd, env, t):
        if t:
            inside.set()
            gate.wait(5)
        return 0
    run = pl.wrap(once, QS, log)
    th = threading.Thread(target=run, args=(["x", QS[0]], {}, 1))
    th.start()
    inside.wait(5)
    run(["x", QS[1]], {}, 0)
    run(["x", QS[0]], {}, 0)
    gate.set()
    th.join()
    run(["x", QS[0]], {}, 0)
    assert ["TRUNG DE" in m for m in out] == [False, False, True, False]


def test_logging_error_never_blocks_the_session():
    out, log = _cap()
    run = pl.wrap(lambda *a: "ran", QS, log)
    assert run(["docker", "-v", "/no/such/dir:/work"], {}, 1) == "ran" and "khong do duoc" in out[0]
