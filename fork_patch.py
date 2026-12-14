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
# 12/12: ban goc doi tran thanh hang DIRECT_BUDGET_MAX_SEC = 2400.0 (#387), 13/12 len 2700.0 (#392); fork giu 4500 s
# (timeout job 80 phut).
patch("han luot 4500 s", A, [("DIRECT_BUDGET_MAX_SEC = 2700.0\n", "DIRECT_BUDGET_MAX_SEC = 4500.0\n", 1)],
      [("DIRECT_BUDGET_MAX_SEC = 2400.0\n", "DIRECT_BUDGET_MAX_SEC = 4500.0\n", 1)],
      [('min(1080.0, _env_float("FLOP_DIRECT_RUN_BUDGET_SEC"',
        'min(4500.0, _env_float("FLOP_DIRECT_RUN_BUDGET_SEC"', 1)])

# Bo cau hoi: fork_prompts.txt (moi dong mot cau); khong co file thi bien FLOP_GATEWAY_PROMPTS. Ban goc chi lay 200 cau.
_o = 'raw = [p.strip() for p in os.environ.get("FLOP_GATEWAY_PROMPTS", "").split("|") if p.strip()]'
patch("fork_prompts.txt", A, [(_o, 'raw = [p.strip() for p in open("fork_prompts.txt", encoding="utf-8") '
                                   'if p.strip() and not p.startswith("#")] if os.path.exists("fork_prompts.txt") else []\n'
                                   '    raw = raw or [p.strip() for p in os.environ.get("FLOP_GATEWAY_PROMPTS", "").split("|") if p.strip()]', 1),
                              ("raw[:200]", "raw[:1000]", 2)])

# 12/12: voucher = tien coc cua phien PAID, faucet tra 2 x so da chi -> vi hieu qua nhat coc gan het so du roi xin lai
# (10 -> 20 -> 39 -> 78 -> 155 -> 309). 13/12 chu vi chot lam theo: dat HET so du kha dung vao MOT phien (tran 200). Van chiu HARD_MAX_FLOP (200) va FLOP_DIRECT_FEE_RESERVE cua ban goc.
_L = 'max_flop, tokens, plan = cfg["max_flop"], cfg["max_tokens"], None\n'
_i = next((x[:len(x) - len(x.lstrip())] for x in open(D, encoding="utf-8") if x.lstrip() == _L), "")
_c = '''try:
    _fa = avail() if max_flop is not None else None
except NameError:
    _fa = None
if _fa is not None and _fa >= 1:
    _fe = _fa.quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    max_flop = format(min(Decimal(str(max_flop)), _fe), "f")
'''
patch("coc het so du", D, [(_i + _L, _i + _L + "".join(_i + x + "\n" for x in _c.strip("\n").split("\n")), 1)])

# 13/12: tran phi co dinh 0.3 FLOP lam bot dung tu 15:00 12/12 (he so phi 63-95x -> phi mo ~0.7 FLOP). Voucher = tien coc,
# nen phi chi can nho so voi coc: cho mo khi phi <= 10% tien coc cua MOT phien (= het so du kha dung).
_H = "high = fmax > 0 and fee_est > fmax\n"
_j = next((x[:len(x) - len(x.lstrip())] for x in open(D, encoding="utf-8") if x.lstrip() == _H), "")
patch("tran phi theo coc", D, [(_j + _H, _j + "if fmax > 0 and raw is not None and raw > 0:\n" + _j +
       "    fmax = max(fmax, (raw * Decimal(\"0.10\")).quantize(Decimal(\"0.001\")))\n" + _j + _H, 1)])

# Hai RPC cua cung mang testnet (khoi goc 0x918abd58... giong nhau, kiem 11/12): cai nao san sang truoc thi dung.
_RPCS = '("https://testnet.flop.network/", "https://flop-testnet-rpc.publicnode.com/")'

# Doc chain (phi, so du, nonce): RPC dang dung bi 429 / loi mang thi hoi cai kia.
patch("doc RPC du phong", A, [("def _rpc_post_retry_429(url, body, timeout, sleep=time.sleep, post=None):\n", f'''FORK_RPCS = {_RPCS}


def _rpc_post_retry_429(url, body, timeout, sleep=time.sleep, post=None):
    if url not in FORK_RPCS:
        return _rpc_post_one(url, body, timeout, sleep, post)
    for u in FORK_RPCS[::-1]:
        try:
            r = (post or requests.post)(u, json=body, timeout=min(timeout, 10),
                                        headers={{"User-Agent": UA, "Content-Type": "application/json"}})
            if r.status_code == 200:
                return r
        except requests.RequestException:
            pass
    return _rpc_post_one(url, body, timeout, sleep, post)


def _rpc_post_one(url, body, timeout, sleep=time.sleep, post=None):
''', 1)])

# Cho RPC du moi de ky (khoi finalized <= 16 s): xoay hai RPC toi da 8 phut, cai nao dat thi CLI dung cai do.
patch("cho RPC", A, [("            return direct_rpc_not_ready(rpc_call)\n", '''            if rpc_url not in FORK_RPCS:
                return direct_rpc_not_ready(rpc_call)
            until, _ss, why, n = time.time() + 480, requests.Session(), "", 0
            while True:
                u = FORK_RPCS[::-1][n % len(FORK_RPCS)]

                def _fast(method, params):
                    r = _ss.post(u, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                                 headers={"User-Agent": UA}, timeout=10)
                    r.raise_for_status()
                    return r.json()["result"]
                why, n = direct_rpc_not_ready(_fast), n + 1
                if not why:
                    os.environ["FORK_RPC_WSS"] = os.environ["FLOP_DIRECT_RECOVER_RPC"] = u.replace("https://", "wss://").rstrip("/")
                    print(f"[direct] RPC san sang sau {n} lan kiem: {u}")
                    return ""
                if time.time() >= until:
                    print(f"[direct] RPC van ban: {why}")
                    return why
                time.sleep(3)
''', 1)])

# CLI: them --rpc (tuy chon chinh thuc). Khong noi duoc wss = tu choi RO RANG truoc khi ky, chua co kenh -> doi RPC, goi lai
# (toi da 12 lan / 10 phut). Boc ham chay CLI nen khong phu thuoc cho goi (loi rieng mo nhieu phien song song).
# Them vao CUOI file, boc ham `_run` dang co: khong phu thuoc khai bao cua no (11/12 toi loi rieng doi dong khai bao).
_W = '''

# --- fork: hai RPC cho CLI ---
FORK_WSS = ("wss://testnet.flop.network", "wss://flop-testnet-rpc.publicnode.com")


def _fork_two_rpc(once):
    import time as _t

    def run(cmd, *a, **kw):
        k = cmd.index("testnet") if isinstance(cmd, (list, tuple)) and "testnet" in cmd else 0
        if not k or cmd[k - 1] != "--network" or "--rpc" in cmd or "docker" not in os.path.basename(str(cmd[0])):
            return once(cmd, *a, **kw)
        cmd, u = list(cmd), os.environ.get("FORK_RPC_WSS") or FORK_WSS[0]
        t0, res = _t.time(), None
        for i in range(13):
            res = once(cmd[:k + 1] + ["--rpc", u] + cmd[k + 1:], *a, **kw)
            err = str(res[2] or "")
            e = last_json(err) or {}
            msg = str(e.get("message") or "").lower()
            if res[0] and "unknown option" in err.lower() and "--rpc" in err:
                return once(cmd, *a, **kw)
            if (not res[0] or e.get("ok") is not False or e.get("channel") or i == 12 or _t.time() - t0 > 600
                    or "outcome unknown" in msg or not any(x in msg for x in _RPC_DOWN_MARKERS)):
                break
            u = FORK_WSS[1 - FORK_WSS.index(u)] if u in FORK_WSS else FORK_WSS[0]
            print(f"[direct] CLI chua noi duoc RPC — doi sang {u}, lan {i + 1}/12", flush=True)
            _t.sleep(5)
        return res
    return run


_run = _fork_two_rpc(_run)
'''
_d = open(D, encoding="utf-8").read()
if all(x in _d for x in ("def _run(", "def last_json(", "_RPC_DOWN_MARKERS")) and "FORK_WSS" not in _d:
    open(D, "w", encoding="utf-8").write(_d.rstrip("\n") + "\n" + _W)
    print("fork patch: CLI hai RPC applied")
else:
    print("::warning title=Fork patch::CLI hai RPC: khong tim thay ham chay CLI — bo qua")
# 14/12: phien 6.06 FLOP mo 12/12 11:15 van LOCKED/open 40+ gio — bot mat dau (khong trong pending, khong trong khung
# chain) nen khong bao gio gui timeout. Quet explorer: kenh cua vi con LOCKED/open qua 3 gio -> dua vao danh sach lay lai
# escrow (flop_recover.mjs chi hoan kenh QUA HAN dung ten vi; kenh khac chi doc). Moi kenh toi da 4 lan, cach nhau 1 gio.
_SW = """    extra = {}
    try:
        import urllib.request as _ur
        _sw = dict(g.get("fork_sweep") or {})
        _u = "https://testnet.flopscan.io/api/compute-channels?limit=100&agent=" + addr
        _rq = _ur.Request(_u, headers={"User-Agent": "flop-agent/1.0", "Accept": "application/json"})  # khong UA -> 403
        _rows = json.loads(_ur.urlopen(_rq, timeout=20).read().decode()).get("data") or []
        _old = [r for r in _rows if isinstance(r, dict) and r.get("paymentStatus") == "LOCKED"
                and r.get("status") == "open" and now - int(r.get("openedAt") or 0) // 1000 > 3 * 3600]
        _have = {str(r.get("channelId") or "").lower() for r in (chain_rows or [])}
        for r in _old:
            cid = str(r.get("channelId") or "").lower()
            t = _sw.get(cid) or [0, 0]
            if cid in _have or t[0] >= 4 or now - t[1] < 3600:
                continue
            _sw[cid] = [t[0] + 1, now]
            chain_rows = list(chain_rows or []) + [r]
            log(f"[fork] quet explorer: kenh {cid[:12]}... LOCKED qua 3 gio -> thu lay lai escrow (lan {t[0] + 1}/4)")
        g["fork_sweep"] = {k: v for k, v in _sw.items() if now - v[1] < 7 * 86400}
    except Exception as _e:
        log(f"[fork] quet explorer kenh khoa loi {type(_e).__name__} — bo qua luot nay")
    if chain_rows:
"""
patch("quet kenh khoa", D, [("    extra = {}\n    if chain_rows:\n", _SW, 1),
                             ('"fail_run", "fee_wait", "fee_last")', '"fail_run", "fee_wait", "fee_last", "fork_sweep")', 1)])
patch("nghi RPC 1 phut", D, [('g.update(wait_until=now + RPC_BACKOFF_SEC, wait_why="rpc unreachable")',
                              'g.update(wait_until=now + 60, wait_why="rpc unreachable")', 1)])
sys.exit(0)
