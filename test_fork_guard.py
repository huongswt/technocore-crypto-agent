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


def go(tmp_path, tx=TX, used=None, held=0, dead=False, cap="", pool=(), env_extra=None):
    """Chay guard voi RPC gia. held = so cho dang giu trong 4 cho."""
    seen = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            q = json.loads(self.rfile.read(int(self.headers["content-length"])))
            seen.append(q)
            if q["method"] == "chain_getHeader":
                res = {"number": "0x64"}
            elif q["method"] == "author_pendingExtrinsics":
                res = list(pool) if pool is not None else None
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
    env = {**os.environ, "FORK_GUARD_LOG": str(log), "FORK_GUARD_RPC": f"http://127.0.0.1:{s.server_port}/", "NODE_OPTIONS": "", "FORK_ESCROW_MAX": cap, **(env_extra or {})}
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


SDK = ["docker", "run", "--rm", "--network", "host", "-w", "/app", "--entrypoint", "node", "-e", "K", "img", "--input-type=module"]


def test_prepare_works_with_and_without_a_work_mount(tmp_path):
    for base in (SDK, ["docker", "run", "--rm", "-v", f"{tmp_path}:/work", "-e", "K", "img", "session", "run"]):
        cmd, logf, why = g.prepare(base)
        d = os.path.dirname(logf)
        assert why == "" and cmd == ["docker", "run", "-v", f"{d}:/forkguard", "-e", g.OPT] + base[2:]
        assert os.path.exists(os.path.join(d, "fork_guard.cjs")) and not list(tmp_path.iterdir())
        shutil.rmtree(d)


def test_prepare_keeps_existing_node_options():
    cmd, logf, _ = g.prepare(["docker", "run", "-e", "NODE_OPTIONS=--max-old-space-size=99", "img", "x"])
    assert "NODE_OPTIONS=--max-old-space-size=99 " + g.REQ in cmd and g.OPT not in cmd
    shutil.rmtree(os.path.dirname(logf))


def test_prepare_leaves_other_commands_alone(monkeypatch):
    imp = ["docker", "run", "-v", "/x:/work", "img", "keys", "import"]
    assert g.prepare(imp) == (imp, None, "")                      # lenh mang khoa: khong dung vao
    for other in (["node", "x", "y"], ["docker", "run", "-e", "NODE_OPTIONS", "img"]):
        cmd, logf, why = g.prepare(other)
        assert cmd == other and logf is None and why              # bo qua thi phai noi ly do
    monkeypatch.setenv("FORK_GUARD", "off")
    assert g.prepare(SDK) == (SDK, None, "")


def test_wrap_reports_cleans_up_and_survives_errors():
    out, dirs = [], []

    def once(cmd, env, t):
        dirs.append(cmd[3][:-len(":/forkguard")])
        with open(os.path.join(dirs[-1], "fork_guard.log"), "w") as f:
            f.write("nap global\nnap node v22\n" + ("gui, offer con tot (90 ms, global)\n" if len(dirs) == 1 else ""))
        return 0, "ok", ""
    run = g.wrap(once, out.append)
    assert run(SDK, {}, 5) == (0, "ok", "") and run(SDK, {}, 5)[0] == 0
    assert out == ["::warning title=fork guard::gui, offer con tot (90 ms, global)",
                   "::warning title=fork guard::nap global; nap node v22; khong thay lenh mo nao di qua"]
    assert not any(os.path.exists(d) for d in dirs)
    assert g.wrap(lambda *a: 1, out.append)(None, {}, 5) == 1


def test_chain_note_is_a_notice_only_once():
    import fork_chain_check as fc
    out = []
    fc._SAID.clear()
    fc._note(out.append, "bo miner thu-lap")
    fc._note(out.append, "bo miner thu-lap")
    assert out == ["::notice title=fork chain::bo miner thu-lap", "[fork chain] bo miner thu-lap"]


@need_node
def test_escrow_above_the_owner_cap_is_not_sent(tmp_path):
    out, log, _ = go(tmp_path, cap="0.99")                        # TX coc 1 FLOP
    assert "SENT author" not in out and "CHAN: coc 1 > tran 0.99 FLOP" in log
    assert "SENT author" in go(tmp_path, cap="1")[0]


def test_owner_cap_is_passed_to_the_guard(monkeypatch):
    monkeypatch.setenv("FLOP_DIRECT_MAX_FLOP", "1.15")
    cmd, logf, _ = g.prepare(SDK)
    assert "FORK_ESCROW_MAX=1.15" in cmd
    shutil.rmtree(os.path.dirname(logf))


RIVAL = "0x" + (b"\xcd\x07\x84" + bytes([5] * 100) + b"\x67\x34" + OFFER + bytes([6] * 64) + MH + bytes(80)).hex()
OTHER = RIVAL.replace(NON.hex(), "11" * 8)


@need_node
def test_offer_already_waiting_in_the_pool_is_not_sent(tmp_path):
    out, log, _ = go(tmp_path, pool=[OTHER, RIVAL])
    assert "SENT author" not in out and json.loads(out.split("MSG ")[1])["id"] == 42
    assert "CHAN: offer dang co lenh khac cho" in log and RIVAL[:40] not in log


@need_node
def test_pool_with_other_offers_or_our_own_copy_still_sends(tmp_path):
    out, log, _ = go(tmp_path, pool=[OTHER, TX])
    assert "SENT author" in out and "hang cho sach" in log


@need_node
def test_unreadable_pool_keeps_the_old_check(tmp_path):
    out, log, _ = go(tmp_path, pool=None)
    assert "SENT author" in out and "offer con tot" in log and "khong doc duoc hang cho" in log
    assert "SENT author" not in go(tmp_path, pool=None, used="0x01")[0]


@need_node
def test_pool_check_can_be_switched_off(tmp_path):
    out, _, seen = go(tmp_path, pool=[RIVAL], env_extra={"FORK_GUARD_POOL_MS": "0"})
    assert "SENT author" in out and "author_pendingExtrinsics" not in [q["method"] for q in seen]


def signed(tip, era=b"\x05\x00", nonce=b"\x04", sig=b"\x01" + bytes([7] * 64)):
    """Lenh mo cua vi khac, dau lenh dung khuon that; `tip` la compact."""
    body = b"\x84\x00" + bytes([5] * 32) + sig + era + nonce + tip + b"\x00\x67\x34" + OFFER + bytes([6] * 64) + MH
    return "0x" + (((len(body) << 2) | 1).to_bytes(2, "little") + body).hex()


BIG = b"\x13" + (58 * 10 ** 15).to_bytes(8, "little")              # 0,058 FLOP


@need_node
def test_rival_without_a_tip_does_not_block_the_offer(tmp_path):
    out, log, _ = go(tmp_path, pool=[signed(b"\x00"), signed(b"\x00", era=b"\x00", nonce=b"\x15\x01")])
    assert "SENT author" in out and "hang cho sach" in log


@need_node
def test_rival_with_a_tip_still_blocks_even_behind_a_free_one(tmp_path):
    for rival in (signed(BIG), signed(b"\x04"), signed(BIG, era=b"\x00"), signed(BIG, sig=b"\x02" + bytes([7] * 65))):
        out, log, _ = go(tmp_path, pool=[signed(b"\x00"), rival])
        assert "SENT author" not in out and "CHAN: offer dang co lenh khac cho" in log
