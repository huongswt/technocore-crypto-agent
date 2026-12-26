"""Kiem offer lan cuoi truoc khi gui lenh mo (fork_guard.cjs / fork_guard.py)."""
import hashlib
import json
import os
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import fork_chain_check as c
import fork_guard as g

NODE = shutil.which("node")
M, MH, NON = bytes(range(32)), bytes([7] * 32), (5753199949433145591).to_bytes(8, "little")
OFFER = M + MH + b"\x02" + bytes([9] * 32) + (10 ** 18).to_bytes(16, "little") + bytes(12) + b"\1\0\0\0" + (900).to_bytes(4, "little") + NON + b"\0"
TX = "0x" + (b"\xcd\x07\x84" + bytes(100) + b"\x67\x34" + OFFER + bytes(64) + MH + bytes(80)).hex()
K = {"used": c.key("UsedOfferNonces", M, NON), "res": c.key("MinerCapacityReservations", M),
     "cap": "0x" + c.twox("HwCalibration").hex() + c.CAP + c._b128(M).hex(), "rate": c.key("MinerCapacityReservationRate", M)}
JS = r"""
globalThis.WebSocket = class extends EventTarget { send (d) { console.log('SENT ' + JSON.parse(d).method) } }
require(process.argv[1])
const w = new WebSocket(); w.addEventListener('message', e => console.log('MSG ' + e.data))
w.send(JSON.stringify({ id: 1, method: 'chain_getHeader', params: [] }))
w.send(JSON.stringify({ id: 42, method: 'author_submitAndWatchExtrinsic', params: [process.argv[2]] }))
"""


def go(tmp_path, tx=TX, used=None, held=0, dead=False):
    """Chay guard voi RPC gia. held = so cho dang giu trong 4 cho."""
    seen = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            q = json.loads(self.rfile.read(int(self.headers["content-length"])))
            seen.append(q)
            if q["method"] == "chain_getHeader":
                res = {"number": "0x64"}
            else:
                rows = b"".join(bytes([i] * 32) + (10).to_bytes(8, "little") + (500).to_bytes(4, "little") for i in range(held))
                v = {K["used"]: used, K["res"]: "0x" + (bytes([held << 2]) + rows).hex(),
                     K["cap"]: "0x" + (40).to_bytes(8, "little").hex(), K["rate"]: "0x" + (10).to_bytes(8, "little").hex()}
                res = [{"changes": [[k, v[k]] for k in q["params"][0]]}]
            b = b"loi" if dead else json.dumps({"result": res}).encode()
            self.send_response(200)
            self.send_header("content-length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def log_message(self, *a):
            pass
    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    log = tmp_path / "g.log"
    env = {**os.environ, "FORK_GUARD_LOG": str(log), "FORK_GUARD_RPC": f"http://127.0.0.1:{s.server_port}/", "NODE_OPTIONS": ""}
    try:
        p = subprocess.run([NODE, "-e", JS, g.SRC, tx], env=env, capture_output=True, text=True, timeout=30)
    finally:
        s.shutdown()
    assert p.returncode == 0, p.stderr
    return p.stdout, log.read_text(encoding="utf-8"), seen


need_node = pytest.mark.skipif(not NODE, reason="can node")


@need_node
def test_good_offer_is_sent(tmp_path):
    out, log, _ = go(tmp_path)
    assert "SENT chain_getHeader" in out and "SENT author_submitAndWatchExtrinsic" in out and "MSG" not in out
    assert "offer con tot" in log


@need_node
def test_used_offer_is_not_sent(tmp_path):
    out, log, _ = go(tmp_path, used="0x01")
    assert "SENT author" not in out
    m = json.loads(out.split("MSG ")[1])
    assert m["id"] == 42 and m["error"]["code"] == 1010
    assert "CHAN: offer da bi agent khac dung" in log and TX[:40] not in log


@need_node
def test_full_miner_is_not_sent_but_last_slot_is(tmp_path):
    assert "SENT author" not in go(tmp_path, held=4)[0]
    assert "SENT author" in go(tmp_path, held=3)[0]


@need_node
def test_unreadable_chain_or_unknown_tx_still_sends(tmp_path):
    out, log, _ = go(tmp_path, dead=True)
    assert "SENT author" in out and "khong kiem duoc" in log
    out, _, seen = go(tmp_path, tx="0x" + (b"\x67\x34" + bytes(range(256))).hex() * 4, used="0x01")
    assert "SENT author" in out and not seen


@need_node
def test_blake2_matches_python(tmp_path):
    js = "const m=require(process.argv[1]);for(const n of [0,8,32,128])console.log(m.b2(Buffer.alloc(n,5)).toString('hex'))"
    env = {**os.environ, "FORK_GUARD_TEST": "1", "FORK_GUARD_LOG": str(tmp_path / "x")}
    p = subprocess.run([NODE, "-e", js, g.SRC], env=env, capture_output=True, text=True, timeout=30)
    assert p.stdout.split() == [hashlib.blake2b(bytes([5] * n), digest_size=16).hexdigest() for n in (0, 8, 32, 128)]


def test_prepare_only_touches_session_commands(tmp_path):
    base = ["docker", "run", "--rm", "-v", f"{tmp_path}:/work", "-e", "K", "img", "session", "run"]
    cmd, logf = g.prepare(base)
    assert cmd == ["docker", "run", "-e", g.OPT] + base[2:] and (tmp_path / "fork_guard.cjs").exists() and logf
    for other in (base[:-2] + ["keys", "import"], ["node", "x"], ["docker", "run", "img"], base[:3] + ["-e", "NODE_OPTIONS=x"] + base[3:]):
        assert g.prepare(other) == (other, None)


def test_off_switch(tmp_path, monkeypatch):
    monkeypatch.setenv("FORK_GUARD", "off")
    c_ = ["docker", "run", "-v", f"{tmp_path}:/work", "img"]
    assert g.prepare(c_) == (c_, None)


def test_wrap_reports_and_survives_errors(tmp_path):
    out = []

    def once(cmd, env, t):
        (tmp_path / "fork_guard.log").write_text("nap node v22\ngui, offer con tot (90 ms, global)\n")
        return 0, "ok", ""
    assert g.wrap(once, out.append)(["docker", "run", "-v", f"{tmp_path}:/work", "img"], {}, 5) == (0, "ok", "")
    assert out == ["::notice title=fork guard::gui, offer con tot (90 ms, global)"]
    assert g.wrap(lambda *a: 1, out.append)(None, {}, 5) == 1
