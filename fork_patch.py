"""Cac doan va rieng cua fork, ap len ma nguon SAU khi loi rieng duoc chep vao (buoc "Fork patch" trong agent_cron.yml).

Moi doan tu kiem: khong tim thay cho va, hoac va xong ma file khong bien dich duoc, thi bo qua va canh bao — khong bao gio
lam sap bot (11/12: loi rieng doi cau truc, doan va cu gay loi cu phap nen 3 luot lien that bai)."""
import sys

D, A = "flop_direct.py", "agent_cron.py"


def patch(name, path, *variants):
    """`variants`: moi bien the la danh sach (cu, moi, so lan xuat hien); bien the dau tien khop va bien dich duoc thi dung."""
    src, why = open(path, encoding="utf-8").read(), "khong tim thay cho va"
    for pairs in variants:
        if any(src.count(o) != n for o, _, n in pairs):
            continue
        new = src
        for o, r, _ in pairs:
            new = new.replace(o, r)
        try:
            compile(new, path, "exec")
        except SyntaxError as e:
            why = f"va xong khong bien dich duoc ({e.msg})"
            continue
        open(path, "w", encoding="utf-8").write(new)
        print(f"fork patch: {name} applied")
        return True
    print(f"::warning title=Fork patch::{name}: {why} — bo qua")
    return False


# Luon canh phi khi phi cao (ban goc "ep mo" sau FEE_WAIT_H, vi it tien thi ep khong noi).
patch("canh phi", D, [("if high and (now - since < wait_max or recent_ok) and watch_s > 0 and raw is not None and not late:",
                       "if high and watch_s > 0 and raw is not None and not late:", 1)])
patch("han luot 4500 s", A, [('min(1080.0, _env_float("FLOP_DIRECT_RUN_BUDGET_SEC"',
                              'min(4500.0, _env_float("FLOP_DIRECT_RUN_BUDGET_SEC"', 1)])

# Bo cau hoi: fork_prompts.txt (moi dong mot cau); khong co file thi bien FLOP_GATEWAY_PROMPTS. Ban goc chi lay 200 cau.
_o = 'raw = [p.strip() for p in os.environ.get("FLOP_GATEWAY_PROMPTS", "").split("|") if p.strip()]'
patch("fork_prompts.txt", A, [(_o, 'raw = [p.strip() for p in open("fork_prompts.txt", encoding="utf-8") '
                                   'if p.strip() and not p.startswith("#")] if os.path.exists("fork_prompts.txt") else []\n'
                                   '    raw = raw or [p.strip() for p in os.environ.get("FLOP_GATEWAY_PROMPTS", "").split("|") if p.strip()]', 1),
                              ("raw[:200]", "raw[:1000]", 2)])

# Faucet 11/12: moi lan nhan = 2 x so FLOP da chi (tran 1000/24h). Vi con > 9.5 FLOP dung duoc -> coc 1/10 so do moi phien
# (toi da 10); it hon thi giu FLOP_DIRECT_MAX_FLOP. Miner doi coc toi thieu cao hon: nang dung muc do, vi khong du thi bo qua.
# Lay dung thut dong cua cho va (loi rieng dat doan nay sau hon ban cong khai). `avail` khong co o do thi giu muc cu.
_L = 'max_flop, tokens, plan = cfg["max_flop"], cfg["max_tokens"], None\n'
_i = next((x[:len(x) - len(x.lstrip())] for x in open(D, encoding="utf-8") if x.lstrip() == _L), "")


def _ind(code):
    return _i + _L + "".join(_i + x + "\n" for x in code.strip("\n").split("\n"))


_b = '''
try:
    _fa = avail() if max_flop is not None else None
except NameError:
    _fa = None
if _fa is not None and _fa > Decimal("9.5"):
    _fe = min(Decimal(10), _fa / 10).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    max_flop = format(max(Decimal(str(max_flop)), _fe), "f")
_mn = {"5DLMZtB5": Decimal("3.5"), "5DJRKDKx": Decimal("2.48")}.get(m["miner"][:8])
'''
patch("escrow theo so du", D,
      [(_i + _L, _ind(_b + '''if _fa is not None and _mn is not None and Decimal(str(max_flop)) < _mn:
    if _fa < _mn:
        last = ("below_floor", f"miner {m['miner'][:8]} can coc {_mn} FLOP, vi chua du")
        continue
    max_flop = format(_mn, "f")
'''), 1)],
      [(_i + _L, _ind(_b + '''if _fa is not None and _mn is not None and Decimal(str(max_flop)) < _mn <= _fa:
    max_flop = format(_mn, "f")
'''), 1)])

# RPC testnet tra 429 phan lon thoi gian: doi trong luot (toi da 8 phut, cach 5 s, giu ket noi) thay vi bo ca luot.
patch("cho RPC", A, [("            return direct_rpc_not_ready(rpc_call)\n", '''            why, until, _ss = direct_rpc_not_ready(rpc_call), time.time() + 480, requests.Session()
            def _fast(method, params):
                for k in range(1 if method == "chain_getFinalizedHead" else 4):
                    if k:
                        time.sleep(1)
                    r = _ss.post(rpc_url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                                 headers={"User-Agent": UA}, timeout=10)
                    if r.status_code != 429:
                        break
                r.raise_for_status()
                return r.json()["result"]
            while why and time.time() < until:
                time.sleep(5)
                why = direct_rpc_not_ready(_fast)
            print(f"[direct] RPC {'san sang' if not why else 'van ban: ' + why}")
            return why
''', 1)])

# CLI khong noi duoc wss cua chain: tu choi RO RANG truoc khi ky, chua co kenh -> goi lai (toi da 12 lan / 10 phut). Boc ham
# chay CLI nen khong phu thuoc cho goi (loi rieng co the mo nhieu phien song song).
patch("CLI thu lai RPC", D, [("def _run(cmd, env_extra, timeout):\n", '''def _run(cmd, env_extra, timeout):
    import time as _t
    t0, res = _t.time(), _run_once(cmd, env_extra, timeout)
    if "session" not in cmd or "run" not in cmd:
        return res
    for i in range(12):
        e = last_json(res[2]) or {}
        if (not res[0] or e.get("ok") is not False or e.get("channel") or _t.time() - t0 > 600
                or "outcome unknown" in str(e.get("message") or "").lower()
                or not any(x in str(e.get("message") or "").lower() for x in _RPC_DOWN_MARKERS)):
            break
        print(f"[direct] CLI chua noi duoc RPC — thu lai lan {i + 1}/12 sau 15 s", flush=True)
        _t.sleep(15)
        res = _run_once(cmd, env_extra, timeout)
    return res


def _run_once(cmd, env_extra, timeout):
''', 1)])
patch("nghi RPC 1 phut", D, [('g.update(wait_until=now + RPC_BACKOFF_SEC, wait_why="rpc unreachable")',
                              'g.update(wait_until=now + 60, wait_why="rpc unreachable")', 1)])
sys.exit(0)
