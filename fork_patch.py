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
    # Chi in SO LAN thay / can cua tung cho (khong in ma loi rieng ra log cong khai).
    miss = "; ".join(",".join(f"{src.count(o)}/{n}" for o, _, n in pairs) for pairs in variants)
    print(f"::warning title=Fork patch::{name}: {why} [{miss}] — bo qua")
    return False


# Luon canh phi khi phi cao (ban goc "ep mo" sau FEE_WAIT_H, vi it tien thi ep khong noi).
patch("canh phi", D, [("if high and (now - since < wait_max or recent_ok) and watch_s > 0 and raw is not None and not late:",
                       "if high and watch_s > 0 and raw is not None and not late:", 1)])
# 12/12: ban goc doi tran thanh hang DIRECT_BUDGET_MAX_SEC = 2400.0 (#387), 13/12 len 2700.0 (#392); fork giu 4500 s
# (timeout job 80 phut).
# 21/12 ban goc len 3000.0 (#413), 22/12 len 3400.0 (#415), 27/12 len dung 4500.0 (#457, timeout job 90 phut): giu nguyen.
# 27/12 len 6300.0 (#458, timeout job 120 phut): giu nguyen, luot cua fork van theo FORK_RUN_BUDGET_SEC (6300).
# 28/12 len 7200.0 (#462, timeout job 135 phut): giu nguyen.
patch("han luot 4500 s", A, [("DIRECT_BUDGET_MAX_SEC = 7200.0\n", "DIRECT_BUDGET_MAX_SEC = 7200.0\n", 1)],
      [("DIRECT_BUDGET_MAX_SEC = 6300.0\n", "DIRECT_BUDGET_MAX_SEC = 6300.0\n", 1)],
      [("DIRECT_BUDGET_MAX_SEC = 4500.0\n", "DIRECT_BUDGET_MAX_SEC = 4500.0\n", 1)],
      [("DIRECT_BUDGET_MAX_SEC = 3400.0\n", "DIRECT_BUDGET_MAX_SEC = 4500.0\n", 1)],
      [("DIRECT_BUDGET_MAX_SEC = 3000.0\n", "DIRECT_BUDGET_MAX_SEC = 4500.0\n", 1)],
      [("DIRECT_BUDGET_MAX_SEC = 2700.0\n", "DIRECT_BUDGET_MAX_SEC = 4500.0\n", 1)],
      [("DIRECT_BUDGET_MAX_SEC = 2400.0\n", "DIRECT_BUDGET_MAX_SEC = 4500.0\n", 1)],
      [('min(1080.0, _env_float("FLOP_DIRECT_RUN_BUDGET_SEC"',
        'min(4500.0, _env_float("FLOP_DIRECT_RUN_BUDGET_SEC"', 1)])

# Bo cau hoi: fork_prompts.txt (moi dong mot cau); khong co file thi bien FLOP_GATEWAY_PROMPTS. Ban goc chi lay 200 cau.
_o = 'raw = [p.strip() for p in os.environ.get("FLOP_GATEWAY_PROMPTS", "").split("|") if p.strip()]'
# 16/12 ban goc (#400) doc them FLOP_GATEWAY_PROMPTS_2, tran 600: cau cua fork_prompts.txt dung truoc, roi toi hai bien.
_n = '    raw = []\n    for name in ("FLOP_GATEWAY_PROMPTS", "FLOP_GATEWAY_PROMPTS_2"):\n'
patch("fork_prompts.txt", A, [(_n, '    raw = [p.strip() for p in open("fork_prompts.txt", encoding="utf-8") '
                                   'if p.strip() and not p.startswith("#")] if os.path.exists("fork_prompts.txt") else []\n'
                                   '    for name in ("FLOP_GATEWAY_PROMPTS", "FLOP_GATEWAY_PROMPTS_2"):\n', 1),
                              ("\nGATEWAY_PROMPTS_MAX = 600 ", "\nGATEWAY_PROMPTS_MAX = 1000 ", 1)], [(_o, 'raw = [p.strip() for p in open("fork_prompts.txt", encoding="utf-8") '
                                   'if p.strip() and not p.startswith("#")] if os.path.exists("fork_prompts.txt") else []\n'
                                   '    raw = raw or [p.strip() for p in os.environ.get("FLOP_GATEWAY_PROMPTS", "").split("|") if p.strip()]', 1),
                              ("raw[:200]", "raw[:1000]", 2)])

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
            # 22/12: CLI v0.1.848 tra INVALID_INPUT o `keys import` moi lan dung RPC publicnode (03:50, 04:55, 06:2x) ->
            # goi lai mot lan qua RPC chinh thuc.
            if (res[0] and str(e.get("code") or "") == "INVALID_INPUT" and not e.get("channel") and u != FORK_WSS[0]):
                u = FORK_WSS[0]
                os.environ["FORK_RPC_WSS"] = u
                print(f"[direct] CLI bao INVALID_INPUT qua RPC du phong — goi lai qua {u}", flush=True)
                continue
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
# 22/12: ghi so thu tu cau hoi moi phien (chi doc, xem fork_prompt_log.py) — kiem hai phien song song co trung de.
_d = open(D, encoding="utf-8").read()
if "def _run(" in _d and "fork_prompt_log" not in _d:
    open(D, "w", encoding="utf-8").write(_d.rstrip("\n") + """

try:
    import fork_prompt_log as _fpl
    _run = _fpl.wrap(_run)
except Exception as _e:
    print(f"::warning::fork prompt log: {_e!r}")
""")
    print("fork patch: ghi so cau hoi applied")
else:
    print("::warning title=Fork patch::ghi so cau hoi: khong thay ham _run — bo qua")
# 26/12: kiem offer LAN CUOI ngay truoc khi CLI gui lenh mo (fork_guard.cjs) — boc ngoai cung ham _run.
_d = open(D, encoding="utf-8").read()
if "def _run(" in _d and "fork_guard" not in _d:
    open(D, "w", encoding="utf-8").write(_d.rstrip("\n") + """

try:
    import fork_guard as _fgd
    _run = _fgd.wrap(_run)
except Exception as _e:
    print(f"::warning::fork guard: {_e!r}")
""")
    print("fork patch: kiem offer lan cuoi applied")
else:
    print("::warning title=Fork patch::kiem offer lan cuoi: khong thay ham _run — bo qua")
# 14/12: phien 6.06 FLOP mo 12/12 11:15 van LOCKED/open 40+ gio — bot mat dau (khong trong pending) nen khong bao gio
# gui timeout. Ban va theo cho trong ham bi loi rieng doi cau truc ("khong tim thay cho va" moi luot) -> gio GOI BOC
# run_step o cuoi file: sau luot chinh, quet explorer, kenh cua vi con LOCKED/open qua 3 gio -> recover_channels
# (flop_recover.mjs chi hoan kenh QUA HAN dung ten vi). Moi kenh toi da 4 lan, cach nhau 1 gio; chi khi luot con >= 400 s.
_SW = r'''

# --- fork: quet kenh khoa (boc run_step) ---
_DURABLE_TOP = tuple(_DURABLE_TOP) + ("fork_sweep",)


def _fork_sweep_wrap(_orig):
    def run_step(state, *a, **kw):
        out = _orig(state, *a, **kw)
        log = kw.get("log") or print
        try:
            clock, deadline, now = kw.get("clock") or time.time, kw.get("deadline"), int(kw.get("now") or time.time())
            if deadline is not None and deadline - clock() < 400:
                print(f"::notice title=fork sweep::con {int(deadline - clock())} s < 400 s — bo qua luot nay")
                return out
            wkey = fg.wallet_key(kw.get("agent_key"))
            if wkey is None:
                print("::notice title=fork sweep::khong co khoa vi — bo qua")
                return out
            addr = fg.wallet_address(wkey)
            g = state.get(KEY)
            if not isinstance(g, dict):
                print("::notice title=fork sweep::state chua co muc vi — bo qua")
                return out
            import urllib.request as _ur
            _rq = _ur.Request("https://testnet.flopscan.io/api/compute-channels?limit=100&agent=" + addr,
                              headers={"User-Agent": "flop-agent/1.0", "Accept": "application/json"})
            rows = None
            for _i in range(6):                   # explorer hay 503 / "Era-T reader unavailable": thu lai
                try:
                    _j = json.loads(_ur.urlopen(_rq, timeout=20).read().decode())
                    if isinstance(_j, dict) and isinstance(_j.get("data"), list):
                        rows = _j["data"]
                        break
                except Exception:
                    pass
                time.sleep(8)
            if rows is None:
                print("::notice title=fork sweep::explorer loi 6 lan — bo qua luot nay")
                return out
            sw = {k: v for k, v in dict(g.get("fork_sweep") or {}).items() if now - v[1] < 7 * 86400}
            # Kenh con trong pending ma loi rieng da BO (da gui rec_tx / het rec_tries) va im lang qua 3 gio -> cung quet.
            # 28/12: GitHub chi giu 10 ghi chu moi buoc; moi kenh mot dong (8 dong/luot) lam mat ket qua mo kenh -> gop mot dong.
            pend, stuck, dead = set(), [], []
            for p in (g.get("pending") or []):
                if not isinstance(p, dict) or not p.get("channel"):
                    continue
                gave_up = bool(p.get("rec_tx")) or int(p.get("rec_tries") or 0) >= RECOVER_MAX_TRIES
                if not (gave_up and now - int(p.get("rec_at") or p.get("ts") or now) >= 3 * 3600):
                    pend.add(str(p["channel"]).lower())
                    if str(p["channel"]).lower().startswith("0x"):
                        stuck.append(f"{str(p['channel'])[:12]} (lan {p.get('rec_tries') or 0}, {str(p.get('error') or '')[:40]})")
            if stuck:
                print(f"::notice title=fork sweep::{len(stuck)} kenh cho lay lai coc: " + ", ".join(stuck[:3]))
            todo, seen = [], []
            # 22/12: phi hoan that = 1.39 FLOP/kenh o he so 100x (do bang payment_queryInfo) -> chi doi khi coc > phi, khong thi lo.
            try:
                _ff = kw.get("fee_fn")
                _rf = Decimal(str(_ff())) / fee_per_mult() * REFUND_PER_MULT if _ff else None
            except Exception:
                _rf = None
            dear = 0
            for r in rows:
                if not (isinstance(r, dict) and r.get("paymentStatus") == "LOCKED" and r.get("status") == "open"
                        and now - int(r.get("openedAt") or 0) // 1000 > 3 * 3600):
                    continue
                cid = str(r.get("channelId") or "").lower()
                t = sw.get(cid) or [0, 0]
                seen.append(f"{cid[:12]}(lan {t[0]}/4, {'pending' if cid in pend else str(max(0, 3600 - (now - t[1]))) + ' s nua'})")
                if cid and t[0] >= 4:
                    dead.append(cid[:12])
                if not cid or cid in pend or t[0] >= 4 or now - t[1] < 3600:
                    continue
                if _rf is None or Decimal(int(r.get("escrow") or 0)) / 10 ** 18 <= _rf:
                    dear += 1                     # khong biet phi / phi dat hon coc: hoan, khong tinh vao 4 lan thu
                    continue
                sw[cid] = [t[0] + 1, now]
                todo.append(cid)
                log(f"[fork] quet explorer: kenh {cid[:12]}... LOCKED qua 3 gio -> thu lay lai escrow (lan {t[0] + 1}/4)")
            g["fork_sweep"] = sw
            if dead:
                print(f"::notice title=fork sweep::{len(dead)} kenh van LOCKED sau 4/4 lan lay lai — can nguoi xem: " + ", ".join(dead[:4]))
            if dear:
                print(f"::notice title=fork sweep::hoan lay lai {dear} kenh: phi hoan ~{_rf if _rf is None else round(_rf, 2)} FLOP dat hon coc")
            if seen and not todo:
                print("::notice title=fork sweep::kenh LOCKED cu chua toi luot: " + ", ".join(seen[:4]))
            if todo:
                res = recover_channels(todo[:2], wkey=wkey, addr=addr, network=kw.get("network"),
                                       runner=kw.get("runner") or _run, log=log)
                for cid in todo[:2]:
                    d = res.get(cid) or {}
                    print(f"::notice title=fork sweep::kenh {cid[:12]} lan {sw[cid][0]}/4 -> state={d.get('state')} "
                          f"action={d.get('action')} ok={d.get('ok')} {str(d.get('error') or ('khong co ket qua' if not d else ''))[:100]}")
        except Exception as e:
            print(f"::notice title=fork sweep::loi {type(e).__name__} — bo qua luot nay")
        return out
    return run_step


run_step = _fork_sweep_wrap(run_step)
'''
_d = open(D, encoding="utf-8").read()
_need = ("def run_step(state", "def recover_channels(", "_DURABLE_TOP = (", "fg.wallet_key(", "fg.wallet_address(", "\nKEY = ")
if all(x in _d for x in _need) and "_fork_sweep_wrap" not in _d:
    try:
        compile(_d + _SW, D, "exec")
        open(D, "w", encoding="utf-8").write(_d.rstrip("\n") + "\n" + _SW)
        print("fork patch: quet kenh khoa applied")
    except SyntaxError as e:
        print(f"::warning title=Fork patch::quet kenh khoa: khong bien dich duoc ({e.msg}) — bo qua")
else:
    print("::warning title=Fork patch::quet kenh khoa: thieu " + ", ".join(x.strip() for x in _need if x not in _d) + " — bo qua")
# 24/12: vi 15.33 FLOP ma 20:39-21:37 khong mo duoc kenh nao: offer 1 FLOP cua miner tot chi song 20-160 giay (do 21:40, 4 phut
# co 5/20 miner dang), loi hoi MOI miner mot lan, lan luot -> gan nhu luon truot. Boc run_step: truoc khi chon, hoi VONG tat ca
# miner cua bo chon toi khi co miner dang offer <= tran (toi da 240 s) roi chi dua cac miner do cho luot nay. Chi DOC mailbox;
# khong doi luat chon miner, coc hay phi. Khong thay -> chay danh sach nhu cu.
_OP = r'''

# --- fork: cho offer (boc run_step) ---
def _fork_cheap(rows, cap):
    for r in rows or []:
        try:
            if Decimal(str(((r or {}).get("offer") or {}).get("minEscrow"))) / 10 ** 18 <= cap:
                return True
        except (ArithmeticError, ValueError, TypeError, AttributeError):
            continue
    return False


def _fork_usable(e, rows, cap):
    # 30/12: 5Dc82XCn chi chao offer khoa 3600 khoi -> vong hoi dung ngay vi "co offer re", loi bo vi phien 8 luot can khoa <= 1297
    # khoi; >= 3 luot lien hong the du vi 32 FLOP. Offer re phai la offer NGAN, hoac miner du suc chay phien dai.
    locks = []
    for r in rows or []:
        if _fork_cheap([r], cap):
            try:
                locks.append(int(r["offer"].get("maxDuration") or 0))
            except (TypeError, ValueError):
                locks.append(0)                  # khong doc duoc -> de loi tu kiem nhu cu
    if not locks:
        return False
    if min(locks) <= int(_env("FORK_SHORT_LOCK") or 1297):
        return True
    try:
        import fork_long_group as _lg
        import fork_strict as _fs
        pace = _fs.PACE.get(e[0], 0)
        return bool(not pace or pace >= _lg.need(e[0])      # chua do duoc toc do -> de loi quyet nhu cu
                    or _lg.plan([e], lambda *_: rows, cap, float(_env("FLOP_DIRECT_TIMEOUT_SEC") or 0), lambda m: pace))
    except Exception:
        return True


def _fork_rule_ok(miner):
    # 26/12: miner co offer re nhung khong con dat luat (PAID, het han...) lam vong cho dung som, loi bo ngay -> mat luot
    try:
        import fork_strict as _fs_rule
        return not _fs_rule.reason(miner)
    except Exception:
        return True                              # khong kiem duoc -> de loi tu kiem nhu cu


_LONG_NO = {}
_LONG_FIT = [999]                     # so luot nhieu nhat con vua han cua LUOT CHAY nay


def _fork_long_ok(entry, fn, cap):
    # 28/12 chu vi: miner nhom nhieu luot chi can 70% PAID, nhung chi khi offer cua no cho chay tu 12 luot
    try:
        import fork_long_group as _lg
        import fork_strict as _fs
        if entry[0] not in _lg.members() or time.time() - _LONG_NO.get(entry[0], 0) < 180:
            return False
        if _fs.reason(entry[0], turns=_lg.MIN_TURNS):
            _LONG_NO[entry[0]] = time.time()     # chua dat luat: 3 phut sau moi doc lai, khong lam cham vong hoi offer
            return False
        return bool(_lg.plan([entry], fn, cap, float(_env("FLOP_DIRECT_TIMEOUT_SEC") or 0), lambda m: _fs.PACE.get(m, 0))[0])
    except Exception:
        return False


def _fork_dear(entry, rows, cap, left):
    # 30/12 + 31/12 chu vi "cho coc len 4": chi cho phien ~30 luot cua miner nhom va cua fork_long_extra.txt; phien thuong giu tran 1.5.
    # -> so luot, 0 = khong mo. Vi phai du de sau coc + phi con >= 5 (FORK_LONG_ROOM: tinh o phan giu so du).
    try:
        import fork_long_group as _lg
        import fork_strict as _fs
        top = min(Decimal(_env("FORK_ESCROW_LONG") or "0"), Decimal(_env("FORK_LONG_ROOM") or "0"))
        wait = float(_env("FLOP_DIRECT_TIMEOUT_SEC") or 0)
        if (top <= cap or not _fork_cheap(rows, top) or left() < wait or entry[0] not in _lg.turn_members()
                or time.time() - _LONG_NO.get(entry[0], 0) < 180 or not _fs.long_allowed()):
            return 0
        if _fs.reason(entry[0], turns=_lg.MIN_TURNS):
            _LONG_NO[entry[0]] = time.time()
            return 0
        return _lg.dear_turns(_fs.PACE.get(entry[0], 0), _lg.lock_of(rows, top), _lg.dear_wait(entry[0], wait))
    except Exception:
        return 0


def _fork_mark(state):
    g = state.get(KEY) if isinstance(state.get(KEY), dict) else {}
    return g.get("last_attempt"), repr(g.get("fail_run"))


# 30/12: do hang cho 15 phut (12 nghin lenh cua moi vi): chi ~37% lenh mo vao khoi, tip 0.06-0.4 / coc / gio den deu nhu nhau -> truot la
# do may rui, khong phai do miner: thu lai chinh miner nhanh do o vong sau, khong bat nghi 5 phut.
_FORK_SAID = []                          # cac dong log cua loi trong vong san nay


def _fork_expired_free():
    """True khi moi phien hong trong vong nay deu la lenh mo tu het han trong hang cho, khong mat phi."""
    bad = [x for x in _FORK_SAID if "thất bại (mã" in x]
    return bool(bad) and all("no fee was charged" in x for x in bad)


def _fork_free(state, before):
    # Tu moc `before`: chua gui lenh mo nao, hoac lenh cuoi tu huy trong hang cho (khong mat phi, khong loi nao khac duoc dem).
    # 29/12 12:25-13:31Z: 8/9 luot thu dung 1 lenh, bi nguoi khac gianh, roi nghi toi luot sau du vi con 31.81 FLOP.
    g = state.get(KEY) if isinstance(state.get(KEY), dict) else {}
    last, fails = _fork_mark(state)
    if last == before[0]:
        return True
    # 30/12 09:10Z: CLI bao "no live signed offer ... No channel was submitted" (khong mat phi) -> luot bo cuoc sau 2 phut
    return fails == before[1] and any(
        isinstance(st, dict) and any(x in str(st.get("wait_why") or "") for x in ("expired in the pool", "no live offer"))
        and int(st.get("wait_until") or 0) > int(last or 0) for st in (g.get("miners") or {}).values())


def _fork_missed(r, state, before):
    # Luot vua roi chi TRUOT offer: khong mo kenh, khong mat phi, khong ghi so gi -> duoc san tiep trong cung luot
    g = state.get(KEY) if isinstance(state.get(KEY), dict) else {}
    # 28/12 01:55Z: loi tra "paced" vi cho nhom boarders -> luot dung sau 6 phut du con gio; coi nhu truot offer, san tiep
    wait = (isinstance(r, dict) and r.get("outcome") == "paced" and "boarders" in str(r)
            and (os.environ.get("FORK_BOARDERS_WAIT") or "").strip().lower() != "on")
    # 30/12 12:15-12:43Z: 5 lenh mo 46-50 luot deu "offer_taken ... het han truoc khi lenh mo vao khoi" (khong mat phi) -> luot bo cuoc
    free = isinstance(r, dict) and r.get("outcome") == "offer_taken" and "trước khi lệnh mở vào khối" in str(r)
    if free and not r.get("opened") and not r.get("booked") and int(g.get("wait_until") or 0) <= time.time():
        return True
    return (isinstance(r, dict)
            and (wait or r.get("outcome") in ("no_offer", "backoff", "fork_strict", "not_ready", "offer_lookup_error"))
            and not r.get("opened") and not r.get("booked") and _fork_free(state, before)
            and int(g.get("wait_until") or 0) <= time.time())


def _fork_wait_offer(fn, entries, cap, clock, sleep, left, budget=240, gap=4, ok=lambda m: True, dear=lambda e, rows: False,
                     good=lambda hit: True):
    # entries: [(dia chi, model hash, muc goc)] theo thu tu bo chon -> cac muc dang co offer vua tran ([] = het gio)
    from concurrent.futures import ThreadPoolExecutor

    def one(e):
        try:
            rows = fn(e[0], e[1])
            return bool(_fork_cheap(rows, cap) and ok(e[0]) and _fork_usable(e, rows, cap)) or bool(dear(e, rows))
        except Exception:
            return False
    t0 = clock()
    with ThreadPoolExecutor(12) as ex:
        while True:
            hit = [e for e, ok in zip(entries, ex.map(one, entries)) if ok]
            # good: chi thay miner phien ngan ma vi du coc phien dai -> hoi tiep toi het budget (30/12)
            if (hit and good(hit)) or clock() - t0 + gap > budget or left() < 900:
                return hit
            sleep(gap)


HUNT_SEC, HUNT_LEFT = 900, 3000    # san tiep toi da 15 phut; chi khi luot con du cho mot kenh (~31 phut + bien)


def _fork_others(r, state, before, hits):
    # 28/12: loi rieng cho nhom boarders toi 60 phut sau moi kenh, ke ca khi miner khac dat luat dang chao gia vua tran
    # (17:50-18:45Z 27/12: 6 luot lien, vi 36.7 FLOP nam khong). -> cac muc ngoai nhom do de thu lai ngay ([] = giu nguyen)
    g = state.get(KEY) if isinstance(state.get(KEY), dict) else {}
    if (os.environ.get("FORK_BOARDERS_WAIT") or "").strip().lower() == "on" or not isinstance(r, dict):
        return []
    if (r.get("outcome") != "paced" or "boarders" not in str(r) or r.get("opened") or r.get("booked")
            or not _fork_free(state, before) or int(g.get("wait_until") or 0) > time.time()):
        return []
    return [h for h in hits if "boarders" not in h[2]]


def _fork_lost_miners():
    """Dia chi cac miner (trong danh sach va nhom) co lenh mo vua het han khong mat phi."""
    try:
        import fork_long_group as _lg
        known = set(_lg.turn_members())
    except Exception:
        known = set()
    known |= {p[0] for p in (e.split() for e in _env("FLOP_DIRECT_MINERS").split(";")) if p}
    bad = " ".join(x for x in _FORK_SAID if "thất bại (mã" in x)
    return [m for m in known if m[:8] in bad]


def _fork_unrest(state, hits, any_why=False):
    # Loi cho miner "khong co offer" nghi 5 phut; vua thay offer (hoac thu lai ngay trong luot) -> bo rieng lan nghi do.
    # 28/12 01:55Z + 02:02Z: thu lai ma khong bo -> chac chan "backoff", mat offer
    g = state.get(KEY) if isinstance(state.get(KEY), dict) else {}
    for h in hits:
        st = (g.get("miners") or {}).get(_mkey(h[0]))
        if isinstance(st, dict) and (any_why or "offer" in str(st.get("wait_why") or "")):
            st.pop("wait_until", None)
            st.pop("wait_why", None)


def _fork_group_first(_orig, state, a, kw, hits, before, dear=None):
    # 28/12 chu vi: nhom miner nhieu luot di truoc. -> (ket qua, cac miner da thu phien dai ma truot offer); ket qua None = chua mo gi
    try:
        import fork_long_group as _lg
        import fork_strict as _fs
        wait, dl = float(_env("FLOP_DIRECT_TIMEOUT_SEC") or 0), kw.get("deadline")
        room = dl is None or dl - (kw.get("clock") or time.time)() >= wait      # luot sap het gio thi khong mo phien > 16 luot
        dear = dear or {}
        tiers = _lg.plan([h for h in hits if h[0] not in dear], kw["offers_fn"], Decimal(_env("FLOP_DIRECT_MAX_FLOP") or "0"), wait, lambda m: _fs.PACE.get(m, 0),
                         most=_lg.MOST if room and _fs.long_allowed() else _lg.SAFE)
    except Exception as e:
        print(f"::notice title=fork nhieu luot::loi {type(e).__name__} — chay nhu cu")
        return None, []
    tried, last = [], None
    for sel, want in tiers:
        last, missed = _fork_group_call(_orig, state, a, kw, sel, want, before)
        if last is not None and not missed:
            return last, []
        if last is not None:
            tried += sel
        _fork_unrest(state, sel)
    top = _env("FORK_ESCROW_LONG")
    for h in sorted((h for h in hits if h[0] in dear), key=lambda h: -_fs.PACE.get(h[0], 0))[:4]:
        # tung miner mot, dung 1 kenh; OVERPAY 0: loi bo offer > 3 lan chi phi uoc tinh (~0.9 FLOP) -> se loai moi offer 3 FLOP
        # 30/12 17:20-17:57: 7 lan dat 53-59 luot deu "run_budget" (loi chua gio theo SO LUOT, han luot 7200 s) -> ha so luot, thu lai ngay
        want, slow = min(dear[h[0]], _LONG_FIT[0]), _lg.dear_wait(h[0], wait)
        kd = kw if dl is None or slow <= wait else {**kw, "deadline": dl + slow - wait}    # cho them bao lau thi noi han luot bay nhieu
        while True:
            last, missed = _fork_group_call(_orig, state, a, kd, [h], want, before, {
                "FLOP_DIRECT_TIMEOUT_SEC": f"{slow:g}",
                "FLOP_DIRECT_MAX_FLOP": top, "FLOP_DIRECT_ESCROW_CAP": top, "FLOP_DIRECT_MAX_OVERPAY": "0", "FORK_ONE": "1",
                "FLOP_DIRECT_MAX_PER_RUN": "1", "FLOP_DIRECT_PARALLEL": "1"})
            less = _lg.fewer(want)
            if not (less and isinstance(last, dict) and last.get("outcome") == "run_budget" and not last.get("opened")
                    and not last.get("booked") and _fork_free(state, before)):
                break
            want = _LONG_FIT[0] = less
            _fork_unrest(state, [h])
        if last is not None and not missed:
            return last, []
        _fork_unrest(state, [h])
    if dear:                                     # khong bao gio mo cac miner nay o phien thuong
        tried += [h for h in hits if h[0] in dear]
        last = last if last is not None else {"outcome": "no_offer"}
    # 28/12 15:13: goi 26 luot truot offer, lan goi thuong ngay sau mo CUNG miner do voi 8 luot -> chi giu miner khac, vong sau thu lai
    return (last if tried and len(tried) >= len(hits) else None), tried


_BIG_SAID = set()


def _fork_big(_orig, state, a, kw, before):
    # 31/12 chu vi "Cho coc 20": du tien thi chi tim mo phien coc 20 voi hai miner deepseek (fork_big.py). None = chay nhu cu.
    import fork_big as _b
    import fork_strict as _fs
    fn, now = kw.get("offers_fn"), time.time()
    g = state.get(KEY) if isinstance(state.get(KEY), dict) else {}
    if fn is None or int(g.get("wait_until") or 0) > now:
        return None
    now = (kw.get("clock") or time.time)()
    do = _b.phase(float(_env("FORK_LONG_ROOM") or 0), now)
    if not do:
        return None
    if do == "cho":
        print("::notice title=fork coc 20::khong doc duoc cac kenh cua vi -> chua mo, thu lai")
        return {"outcome": "no_offer"}
    top, why, last, fit = f"{_b.top():g}", [], None, 0
    dl = kw.get("deadline")
    kw = {**kw, "deadline": None if dl is None else dl + _b.EXTRA_SEC}
    for h in _b.entries():
        bad, old = _fs.reason(h[0]), os.environ.get("FLOP_DIRECT_MAX_FLOP")
        if bad:
            why.append(f"{h[0][:8]}: {bad}")
            continue
        fit += 1
        try:                                     # chi trong luc hoi: cho thay offer toi tran nay
            os.environ["FLOP_DIRECT_MAX_FLOP"] = top
            want = _b.fits(fn(h[0], h[1]))
        except Exception as e:
            want = 0
            why.append(f"{h[0][:8]}: loi doc offer {type(e).__name__}")
        finally:
            os.environ.pop("FLOP_DIRECT_MAX_FLOP", None) if old is None else os.environ.__setitem__("FLOP_DIRECT_MAX_FLOP", old)
        if not want:
            why.append(f"{h[0][:8]}: chua co offer vua tran")
            continue
        _fork_unrest(state, [h])
        while True:
            last, missed = _fork_group_call(_orig, state, a, kw, [h], want, before, {
                "FLOP_DIRECT_MAX_FLOP": top, "FLOP_DIRECT_ESCROW_CAP": top, "FLOP_DIRECT_MAX_OVERPAY": "0", "FORK_ONE": "1",
                "FLOP_DIRECT_MAX_PER_RUN": "1", "FLOP_DIRECT_PARALLEL": "1", "FLOP_DIRECT_MAX_DURATION_SEC": "2400"})
            less = _lg_fewer(want)
            if not (less and isinstance(last, dict) and last.get("outcome") == "run_budget" and not last.get("opened")
                    and not last.get("booked") and _fork_free(state, before)):
                break
            want = less
            _fork_unrest(state, [h])
        if last is not None and not missed:
            return last
    why = " | ".join(why)
    if why and why not in _BIG_SAID:             # san 15 phut: GitHub chi giu 10 ghi chu, moi ly do in mot lan
        _BIG_SAID.add(why)
        print("::notice title=fork coc 20::" + why)
    # 31/12: ca hai miner khong dat luat, hoac da cho du HOLD giay -> san phien thuong ngay, khong de tien nam yen
    if not fit or not _b.holding(now):
        return None
    return last if last is not None else {"outcome": "no_offer"}


def _lg_fewer(n):
    import fork_long_group as _lg
    return _lg.fewer(n)


def _fork_group_call(_orig, state, a, kw, sel, want, before, extra=None):
    names = (*(extra or {}), "FLOP_DIRECT_MINERS", "FLOP_DIRECT_PREFER_MINERS", "FLOP_DIRECT_AUTO_MINERS", "FLOP_DIRECT_TURNS", "FORK_CORE_LONG")
    old, up = {k: os.environ.get(k) for k in names}, {}
    try:
        import fork_long_group as _lg
        import fork_strict as _fs
        up = _lg.lift(config) if want > 32 else {}
        base = int(_env("FLOP_DIRECT_TURNS") or 1)
        n = _lg.accepted(want, config)[0] if want else base      # want 0: giu 8, loi tu dung 30 (FAST_TURNS=long30)
        if want and n <= base or extra and n < _lg.DEAR_TURNS:
            config.__globals__.update(up)
            return None, False
        # AUTO off: loi khong tu them miner ngoai nhom vao lan goi nhieu luot nay
        os.environ.update({"FLOP_DIRECT_MINERS": "; ".join(h[2] for h in sel), "FLOP_DIRECT_AUTO_MINERS": "off",
                           "FLOP_DIRECT_PREFER_MINERS": ",".join(h[0] for h in sel), "FLOP_DIRECT_TURNS": str(n), **(extra or {})})
        if not want:
            os.environ["FORK_CORE_LONG"] = str(_lg.MOST)          # luat 70% chi cho phien >= 12 luot
    except Exception as e:
        for k, v in old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        config.__globals__.update(up)
        print(f"::notice title=fork nhieu luot::loi {type(e).__name__} — chay nhu cu")
        return None, False
    said, log0 = [], kw.get("log") or print

    def log(msg, *x, **y):                       # GitHub chi giu 10 ghi chu: gom ly do loi bo miner vao dong ket qua
        if any(h[0][:8] in str(msg) for h in sel):
            said.append(str(msg).split("::")[-1][:200])
        return log0(msg, *x, **y)
    try:
        r = _orig(state, *a, **{**kw, "log": log})
    finally:
        config.__globals__.update(up)
        for k, v in old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    how = "loi tu chon" if not want else f"dat {n}" + (f" (muon {want}, tran loi {len(up)} hang so)" if want > 32 else "")
    who = ", ".join(f"{h[0][:8]} (toc do {_fs.PACE.get(h[0], 0):.0f}, nguong {_lg.need(h[0])})" for h in sel)
    how += f" (tran coc {extra['FLOP_DIRECT_MAX_FLOP']})" if extra else ""
    short = bool(extra) and isinstance(r, dict) and r.get("outcome") == "run_budget" and _lg.fewer(n)      # se thu it luot hon: khong ton ghi chu
    print(("" if short else "::warning title=fork nhieu luot::") + f"{who}: {how} luot, loi dung {_lg.chosen(said) or 'chua mo'} -> "
          + (str(r.get("outcome")) if isinstance(r, dict) else "?") + (" | " + " | ".join(dict.fromkeys(said[:4])) if said else ""))
    g = state.get(KEY) if isinstance(state.get(KEY), dict) else {}
    idle = (isinstance(r, dict) and r.get("outcome") == "paced" and not r.get("opened") and not r.get("booked")
            and _fork_free(state, before) and int(g.get("wait_until") or 0) <= time.time())
    return r, bool(idle or _fork_missed(r, state, before))


def _fork_offer_wrap(_orig, sleep=time.sleep):
    # 26/12: 16:25-20:50 khong mo duoc kenh nao: truot offer la het luot, cho cau hinh + cham miner lai tu dau. Gio truot thi hoi lai.
    def hunt(state, *a, **kw):
        clock, dl, n = kw.get("clock") or time.time, kw.get("deadline"), 1
        t0, now0 = clock(), int(kw.get("now") or time.time())
        log0 = kw.get("log") or print

        def log(msg, *x, **y):
            _FORK_SAID.append(str(msg))
            return log0(msg, *x, **y)
        kw["log"] = log
        while True:
            before = _fork_mark(state)
            del _FORK_SAID[:]
            r = once(state, *a, **kw)
            if (kw.get("offers_fn") is None or not _fork_missed(r, state, before) or clock() - t0 > HUNT_SEC
                    or (dl is not None and dl - clock() < HUNT_LEFT)):
                if n > 1:
                    print(f"::notice title=fork san offer::{n} vong trong {clock() - t0:.0f} s -> "
                          + (str(r.get("outcome")) if isinstance(r, dict) else "?"))
                return r
            n += 1
            if _fork_expired_free():             # lenh da het han thi offer do van co the con: khong bat miner nghi 5 phut
                _fork_unrest(state, [(m,) for m in _fork_lost_miners()], any_why=True)
            sleep(5)
            kw["now"] = now0 + int(clock() - t0)

    def once(state, *a, **kw):
        fn, old, hit, dear = kw.get("offers_fn"), {}, [], {}
        try:                                     # 25/12: bo offer da bi dung / miner het cho (doc chain) truoc khi mo
            import fork_chain_check as _cc
            if fn is not None and not getattr(fn, "_fork_chain", False):
                fn = kw["offers_fn"] = _cc.wrap(fn)
        except Exception as e:
            print(f"::notice title=fork chain::loi {type(e).__name__} — mo khong kiem chain")
        mark0 = _fork_mark(state)
        try:
            r = _fork_big(_orig, state, a, kw, mark0)
        except Exception as e:
            if _fork_mark(state) != mark0:       # da gui lenh mo: khong duoc mo them gi trong luot nay
                raise
            print(f"::warning title=fork coc 20::loi {type(e).__name__} — chay nhu cu")
            r = None
        if r is not None:
            return r
        try:
            cap = Decimal(_env("FLOP_DIRECT_MAX_FLOP") or "0")
            clock, dl, now = kw.get("clock") or time.time, kw.get("deadline"), int(kw.get("now") or time.time())
            g = state.get(KEY) if isinstance(state.get(KEY), dict) else {}
            entries = []
            for e in _env("FLOP_DIRECT_MINERS").split(";"):
                p = e.split()
                if len(p) >= 4 and p[3].startswith("0x"):
                    entries.append((p[0], p[3], e.strip()))
            try:
                import fork_long_group as _lg
                entries += _lg.extra_entries({e[0] for e in entries}) if entries else []
            except Exception:
                pass
            # vi can (tran 0.1) hoac ca vi dang nghi (cau dao...) -> khong cho vo ich
            if fn is not None and entries and cap >= Decimal("0.5") and int(g.get("wait_until") or 0) <= now:
                t0 = clock()
                held = g.get("miners") or {}
                def _held(m):                            # dang nghi vi ly do khac "khong co offer": loi se bo, dung cho
                    st = held.get(_mkey(m))
                    return isinstance(st, dict) and int(st.get("wait_until") or 0) > now and "offer" not in str(st.get("wait_why") or "")
                entries = [e for e in entries if not _held(e[0])] or entries
                byaddr = {e[0]: e for e in entries}
                left = lambda: 9e9 if dl is None else dl - clock()

                def _dear(e, rows):
                    n = _fork_dear(e, rows, cap, left)
                    if n:
                        dear[e[0]] = n
                    return n

                def _good(hits):
                    # 30/12: phien 8 luot coc 1 = 0.10 voucher/FLOP, phien 30 luot coc 3 = 0.20: cho phien dai truoc
                    try:
                        import fork_long_group as _lg
                        import fork_strict as _fs
                        if (min(Decimal(top or "0"), Decimal(_env("FORK_LONG_ROOM") or "0")) < 3 or not _fs.long_allowed()
                                or left() < float(_env("FLOP_DIRECT_TIMEOUT_SEC") or 0) + 300):
                            return True
                        group = set(_lg.turn_members())
                        return any(h[0] in dear or h[0] in group for h in hits)
                    except Exception:
                        return True
                top = _env("FORK_ESCROW_LONG")
                try:                             # chi trong luc HOI: cho thay offer toi tran cao; sau do tran ve nhu cu
                    if top and Decimal(top) > cap:
                        os.environ["FLOP_DIRECT_MAX_FLOP"] = top
                    hit = _fork_wait_offer(fn, entries, cap, clock, sleep, left, dear=_dear, good=_good,
                                           ok=lambda m: _fork_rule_ok(m) or _fork_long_ok(byaddr[m], fn, cap))
                finally:
                    os.environ["FLOP_DIRECT_MAX_FLOP"] = str(cap)
                print(f"::notice title=fork offer::hoi vong {len(entries)} miner trong {clock() - t0:.0f} s -> "
                      + (f"{len(hit)} miner co offer <= {cap} FLOP (* = phien dai, toi {top}): " + ", ".join(h[0][:8] + "*" * (h[0] in dear) for h in hit) if hit
                         else "chua ai co offer vua tran"))
                if hit:
                    _fork_unrest(state, hit)             # luot truoc ghi "nghi vi khong co offer": gio da co
                    new = {"FLOP_DIRECT_MINERS": "; ".join(h[2] for h in hit),
                           "FLOP_DIRECT_PREFER_MINERS": ",".join(h[0] for h in hit)}
                    # 28/12: loi tu them miner boarders va hoi chung truoc, offer (song 20-160 s) mat trong luc do
                    if (os.environ.get("FORK_BOARDERS_WAIT") or "").strip().lower() != "on":
                        new["FLOP_DIRECT_AUTO_MINERS"] = "off"
                    old = {k: os.environ.get(k) for k in new}
                    os.environ.update(new)
        except Exception as e:
            print(f"::notice title=fork offer::loi {type(e).__name__} — chay danh sach nhu cu")
        try:
            before = _fork_mark(state)
            r, tried = _fork_group_first(_orig, state, a, kw, hit, before, dear) if hit else (None, [])
            if tried:                            # ca buoc "miner khac" ben duoi cung khong mo cac miner nay voi 8 luot
                gone = {h[0] for h in tried}
                hit = [h for h in hit if h[0] not in gone]
            if r is None:
                if tried:
                    os.environ["FLOP_DIRECT_MINERS"] = "; ".join(h[2] for h in hit)
                    os.environ["FLOP_DIRECT_PREFER_MINERS"] = ",".join(h[0] for h in hit)
                _fork_unrest(state, hit)
                r = _orig(state, *a, **kw)
            rest = _fork_others(r, state, before, hit)
            if rest:                             # AUTO off: loi khong tu them lai miner nhom boarders vao danh sach
                new = {"FLOP_DIRECT_MINERS": "; ".join(h[2] for h in rest), "FLOP_DIRECT_AUTO_MINERS": "off",
                       "FLOP_DIRECT_PREFER_MINERS": ",".join(h[0] for h in rest)}
                for k in new:
                    old.setdefault(k, os.environ.get(k))
                os.environ.update(new)
                _fork_unrest(state, rest)
                r = _orig(state, *a, **kw)
                print(f"::warning title=fork khong cho boarders::thu {len(rest)} miner khac dang co offer -> "
                      + (str(r.get("outcome")) if isinstance(r, dict) else "?"))
            return r
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
    return hunt


run_step = _fork_offer_wrap(run_step)
'''
# 30/12: tran 32 luot cua loi co the la so viet thang trong phep so sanh (khong phai hang so) -> doi 32 thanh 128 o dung cac dong do.
# Chi in SO dong. So luot that van do fork_long_group tinh; loi van tu dung som khi khong kip chot.
import re as _re
_d, _n = open(D, encoding="utf-8").read(), 0
_out = []
for _l in _d.split("\n"):
    if (_re.search(r"turns", _l, _re.I) and _re.search(r"(<=?|>=?|min\(|max\(|,)\s*32(\.0)?\b(?!\s*\*)", _l)
            and not _re.search(r"token|byte|hex|sleep|1024", _l, _re.I) and not _l.lstrip().startswith("#")):
        _l, _k = _re.subn(r"(?<![\w.])32(\.0)?\b", "160", _l)
        _n += _k
    _out.append(_l)
try:
    compile("\n".join(_out), D, "exec")
    if _n:
        open(D, "w", encoding="utf-8").write("\n".join(_out))
    print(f"fork patch: tran luot 32 -> 160: {_n} cho")
except SyntaxError:
    print("::warning title=Fork patch::tran luot: khong bien dich duoc — bo qua")
_d = open(D, encoding="utf-8").read()
if all(x in _d for x in ("def run_step(state", "offers_fn", "def _env(", "def _mkey(", "import time", "import os", "\nKEY = ", "Decimal")) and "_fork_offer_wrap" not in _d:
    try:
        compile(_d + _OP, D, "exec")
        open(D, "w", encoding="utf-8").write(_d.rstrip("\n") + "\n" + _OP)
        print("fork patch: cho offer applied")
    except SyntaxError as e:
        print(f"::warning title=Fork patch::cho offer: khong bien dich duoc ({e.msg}) — bo qua")
else:
    print("::warning title=Fork patch::cho offer: khong thay run_step / offers_fn — bo qua")
# 14/12 20:16: cong faucet chay DAU luot, bot mo phien 173.72 FLOP trong luot roi moi xin -> faucet chi tra 88 (con cho
# trong 1000/24h) va xoa moc chi -> mat ~259 FLOP. Boc flop_agent_claim.run_step: kiem lai han muc NGAY TRUOC khi xin.
_CG = r'''

# --- fork: kiem han muc faucet ngay luc xin ---
def _fork_gate_wrap(_orig):
    def run_step(rec, wallet_priv, address, now, *a, **kw):
        if isinstance(rec, dict) and int(now) < int(rec.get("next_ts") or 0):
            return _orig(rec, wallet_priv, address, now, *a, **kw)      # chua toi luot: ban goc tra "wait"
        try:
            import fork_faucet_gate as _fg
            ok, why, until = _fg.claim_check(float(now))
        except Exception as e:
            ok, why, until = False, f"loi {type(e).__name__} -> GIU", float(now) + 300
        if not ok:
            print(f"::notice title=fork faucet::luc xin: {why}")
            r = dict(rec) if isinstance(rec, dict) else {}
            r["next_ts"] = int(until or (float(now) + 300))
            r["at"] = int(now)
            r["last_outcome"] = "fork_hold"
            return r, "fork_hold", None
        print(f"::notice title=fork faucet::luc xin: {why}")
        return _orig(rec, wallet_priv, address, now, *a, **kw)
    return run_step


run_step = _fork_gate_wrap(run_step)

# 25/12 chu vi: 503 thi cho DUNG so giay faucet hen (22-36) roi gui lai cung nonce, khong theo nhip 20 s cua ban chinh #447.
def busy_pause(wait):
    if wait is None: return 30, "faucet khong hen"
    return max(20, int(wait)), f"faucet hen {int(wait)}s"
'''
_c = open("flop_agent_claim.py", encoding="utf-8").read()
if "def run_step(rec, wallet_priv, address" in _c and "_fork_gate_wrap" not in _c:
    try:
        compile(_c + _CG, "flop_agent_claim.py", "exec")
        open("flop_agent_claim.py", "w", encoding="utf-8").write(_c.rstrip("\n") + "\n" + _CG)
        print("fork patch: kiem faucet luc xin applied")
    except SyntaxError as e:
        print(f"::warning title=Fork patch::kiem faucet luc xin: khong bien dich duoc ({e.msg}) — bo qua")
else:
    print("::warning title=Fork patch::kiem faucet luc xin: khong thay run_step cua flop_agent_claim — bo qua")
patch("nghi RPC 1 phut", D, [('g.update(wait_until=now + RPC_BACKOFF_SEC, wait_why="rpc unreachable")',
                              'g.update(wait_until=now + 60, wait_why="rpc unreachable")', 1)])
# 24/12: 8 lenh mo kenh lien tiep "outcome unconfirmed (Timeout)" luc mang nghen (khong mat phi) -> cau dao CUA LOI nghi 6 gio
# (roi 12, 24 gio) trong khi vi du tien. Chu vi chot cau dao nghi 60 phut -> loi cung 60 phut, khong nhan doi.
# Lan nghi dai con luu trong state cua ban cu thi go luon (thu lai mot luot, loi nua thi lai nghi 60 phut).
patch("cau dao loi 60 phut", D, [
    ("FAIL_BREAKER_HOLD_SEC = 6 * 3600\n", "FAIL_BREAKER_HOLD_SEC = 3600\n", 1),
    ("FAIL_BREAKER_HOLD_MAX_SEC = 24 * 3600\n", "FAIL_BREAKER_HOLD_MAX_SEC = 3600\n", 1),
    ('    if int(g.get("wait_until") or 0) > now:\n        return done("backoff"',
     '    if g.get("wait_why") == "fail breaker" and int(g.get("wait_until") or 0) > now + FAIL_BREAKER_HOLD_SEC:\n'
     '        g.pop("wait_until", None)\n        g.pop("wait_why", None)\n'
     '        log("[direct] fork: go cau dao 6 gio cua ban cu (chu vi chot 60 phut)")\n'
     '    if int(g.get("wait_until") or 0) > now:\n        return done("backoff"', 1)])
# 24/12 08:52: het 60 phut nghi, miner dau tien "has no valid ready info proof" (miner chua san sang, chua gui giao dich, khong
# mat phi) van bi dem la phien hong -> nghi them 60 phut ma chua thu miner nao khac. Loi goc da noi khong dem miner chua san
# sang -> bo rieng loi nay; miner do van nghi rieng. Loi that (Timeout, Dropped, bi hoan...) van dem nhu cu.
patch("cau dao bo qua miner chua san sang", D, [
    ('    fr = dict(g.get("fail_run") or {})\n    fr["n"] =',
     '    if "no valid ready info proof" in str(msg or "").lower():\n        return\n'
     '    fr = dict(g.get("fail_run") or {})\n    fr["n"] =', 1),
    ('    if g.get("wait_why") == "fail breaker" and int(g.get("wait_until") or 0) > now + FAIL_BREAKER_HOLD_SEC:\n',
     '    if g.get("wait_why") == "fail breaker" and (int(g.get("wait_until") or 0) > now + FAIL_BREAKER_HOLD_SEC\n'
     '            or "no valid ready info proof" in str((g.get("fail_run") or {}).get("last") or "").lower()):\n', 1),
    ('go cau dao 6 gio cua ban cu (chu vi chot 60 phut)', 'go cau dao oan (nghi 6 gio cua ban cu / miner chua san sang)', 1)])
# 24/12 09:26: kenh 09:18 dang chay tot (PAID 11.47M G_n) thi lenh mo thu hai Timeout -> "11 phien lien that bai", nghi 60 phut;
# kenh kia xong chi xoa chuoi loi, KHONG go lan nghi. Phien thanh cong / PAID = mang van mo duoc -> go luon lan nghi do.
patch("thanh cong thi go cau dao", D, [
    ('    g.pop("fail_run", None)\n',
     '    g.pop("fail_run", None)\n    if g.get("wait_why") == "fail breaker":\n'
     '        g.pop("wait_until", None)\n        g.pop("wait_why", None)\n', 1),
    ('    if g.get("wait_why") == "fail breaker" and (int(g.get("wait_until") or 0) > now + FAIL_BREAKER_HOLD_SEC\n',
     '    if g.get("wait_why") == "fail breaker" and (not g.get("fail_run") or int(g.get("wait_until") or 0) > now + FAIL_BREAKER_HOLD_SEC\n', 1)])
# 24/12 chu vi "coc theo miner": coc = minEscrow cua offer; san 0.5 vi faucet chi cho xin tiep khi da chi >= 0.5 tu lan nhan truoc.
patch("san coc 0.5", D, [('"min_escrow": Decimal(esc),', '"min_escrow": max(Decimal(esc), Decimal("0.5")),', 1)])
# 27/12 11:15: miner doi 0.1 bi bo oan ("minEscrow 0.5 > escrow 0.1"): loi lay coc tu choose_escrow (0.1), luc kiem lai lay tu
# pick_offer (san 0.5). Dat san ngay o choose_escrow -> moi noi cung mot so.
_FL = '''

# --- fork: san coc 0.5 o choose_escrow ---
def _fork_floor_wrap(_orig):
    def choose(*a, **kw):
        r = _orig(*a, **kw)
        try:
            if r[0] is not None and Decimal(str(r[0])) < Decimal("0.5"):
                return ("0.5", "escrow theo offer, san 0.5 FLOP") + tuple(r[2:])
        except (ArithmeticError, TypeError, IndexError):
            pass
        return r
    return choose


choose_escrow = _fork_floor_wrap(choose_escrow)
'''
_d = open(D, encoding="utf-8").read()
if "def choose_escrow(" in _d and "Decimal" in _d and "_fork_floor_wrap" not in _d:
    open(D, "w", encoding="utf-8").write(_d.rstrip("\n") + "\n" + _FL)
    print("fork patch: san coc choose_escrow applied")
elif "_fork_floor_wrap" not in _d:
    print("::warning title=Fork patch::san coc choose_escrow: khong thay ham — bo qua")
# 22/12: CLI v0.1.848 doi khi tra INVALID_INPUT o `keys import` (03:26-03:41 mo 5 kenh, 03:50 va 04:55 loi). Nap khoa
# khong ton FLOP nen nghi 10 phut thay 1 gio.
patch("nghi keys import 10 phut", D, [('g.update(wait_until=now + ERROR_BACKOFF_SEC, wait_why="keys import")',
                                      'g.update(wait_until=now + 600, wait_why="keys import")', 1)])
# 22/12: miner manh (m45/m50/m51/m53...) dang nhieu offer cung luc (0.45, 1.15, 10 FLOP), doi lien tuc. Gap dung luc chi thay
# muc 10 -> loi goc bo miner 1 GIO. Chua gui giao dich nao nen khong ton phi: xem lai sau 5 phut.
patch("nghi offer cao 5 phut", D, [('st.update(wait_until=now + ERROR_BACKOFF_SEC, wait_why="escrow below offer")',
                                   'st.update(wait_until=now + 300, wait_why="escrow below offer")', 1)])
# 15/12 chu vi chot: tran mot phien 400 FLOP (loi goc chan cung 200). Gan lai hang so o cuoi module: cac ham doc ten
# toan cuc luc chay nen nhan 400.
_h = open(D, encoding="utf-8").read()
if "HARD_MAX_FLOP = Decimal(" in _h and "fork: tran 400" not in _h:
    _x = '\n\nHARD_MAX_FLOP = Decimal("400")  # fork: tran 400\n'
    try:
        compile(_h + _x, D, "exec")
        open(D, "w", encoding="utf-8").write(_h.rstrip("\n") + _x)
        print("fork patch: tran coc 400 applied")
    except SyntaxError as e:
        print(f"::warning title=Fork patch::tran coc 400: khong bien dich duoc ({e.msg}) — bo qua")
else:
    print("::warning title=Fork patch::tran coc 400: khong thay HARD_MAX_FLOP — bo qua")
# 15/12 21:29: loi goc thu phien cho vua so du toi MIN_FIT_ESCROW 0.5 -> mo phien 0.83 FLOP, trai luat chu vi
# "khong mo phien duoi 4". Gan lai o cuoi module: duoi 4 FLOP thi dung (low_balance), cho faucet.
_h = open(D, encoding="utf-8").read()
if "MIN_FIT_ESCROW = Decimal(" in _h and "fork: coc toi thieu 4" not in _h:
    _x = '\n\nMIN_FIT_ESCROW = Decimal(os.environ.get("FORK_MIN_SESSION") or "1")  # fork: coc toi thieu 4\n'
    try:
        compile(_h + _x, D, "exec")
        open(D, "w", encoding="utf-8").write(_h.rstrip("\n") + _x)
        print("fork patch: coc toi thieu 4 applied")
    except SyntaxError as e:
        print(f"::warning title=Fork patch::coc toi thieu 4: khong bien dich duoc ({e.msg}) — bo qua")
else:
    print("::warning title=Fork patch::coc toi thieu 4: khong thay MIN_FIT_ESCROW — bo qua")
# 17/12 chu vi chot: voucher tinh theo compute (khong theo coc) -> de DAI (~3000 tu van ban that + yeu cau phan tich)
# dung truoc. FORK_LONG_PROMPT_WORDS=0 thi tat.
_st = '    stamp = time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(now))\n'
patch("de dai", A, [(_st, '    if int(os.environ.get("FORK_LONG_PROMPT_WORDS") or 0) > 0:\n'
                          '        try:\n'
                          '            import fork_long_prompts as _flp\n'
                          '            raw = _flp.build(60, int(os.environ["FORK_LONG_PROMPT_WORDS"]), now=now) + raw\n'
                          '        except Exception as _e:\n'
                          '            print(f"::warning::fork de dai loi {_e!r}")\n' + _st, 1)])
# 17/12 12:31: 4 phien 2 FLOP deu do 38391 Gn (= 4096 token tra loi + ~700 token de, model 4B): de 3000 chu bi CAT
# con 4000 ky tu truoc khi gui. Noi tran ky tu cua de (FORK_PROMPT_CHARS, mac dinh 24000 ~ 3000 chu ma nguon).
import glob as _glob
_pc = 'int(os.environ.get("FORK_PROMPT_CHARS") or 24000)'
_n = 0
for _f in [D] + sorted(_glob.glob("*.mjs")):
    try:
        _s = open(_f, encoding="utf-8").read()
    except OSError:
        continue
    _t = _s
    if _f.endswith(".py"):
        for _v in ("prompt_i[:4000]", "prompt[:4000]"):
            _t = _t.replace(_v, _v.replace("4000", _pc))
    if _t != _s:
        try:
            if _f.endswith(".py"):
                compile(_t, _f, "exec")
            open(_f, "w", encoding="utf-8").write(_t)
            _n += _s.count("[:4000]") - _t.count("[:4000]")
        except SyntaxError as _e:
            print(f"::warning title=Fork patch::de khong cat: {_f} khong bien dich duoc ({_e.msg})")
print(f"fork patch: de khong cat applied ({_n} cho)" if _n else "::warning title=Fork patch::de khong cat: khong thay [:4000] — bo qua")
# 17/12 chu vi chot: TRUOC MOI PHIEN chi dung miner dat luat fork_strict.py (>= 90% PAID trong 50 kenh hoan tat gan
# nhat toan mang, 10 kenh hoan tat gan nhat khong het han, co PAID trong 60 phut qua; "ready" loi goc kiem ngay sau).
# Doc explorer moi (cache 60 s) moi lan blocked() xet miner -> ap ca cho danh sach co dinh lan phien thu 2 cua luot.
_k = ('        if int(st.get("wait_until") or 0) > now:\n'
      '            return "backoff"\n')
_kn = _k + ('        try:\n'
            '            import fork_strict as _fks\n'
            '            _fw = _fks.reason(m["miner"])\n'
            '        except Exception as _fe:\n'
            '            _fw = f"loi kiem ({type(_fe).__name__})"\n'
            '        if _fw:\n'
            '            if m["miner"] not in _fks_logged:\n'
            '                _fks_logged.add(m["miner"])\n'
            '                log(f"[direct] fork strict: bo miner {m[\'miner\'][:8]}… — {_fw}")\n'
            '            return "fork_strict"\n')
_b = '    def blocked(m):\n'
# 20/12: tu 19/12 ~17Z loi private khong con dong "wait_until -> backoff" ngay trong blocked() -> bien the 2 chen
# phep kiem ngay dau than ham (truoc docstring: docstring thanh bieu thuc thuong, van hop le).
_kb = _b + ('        try:\n'
            '            import fork_strict as _fks\n'
            '            _fw = _fks.reason(m["miner"])\n'
            '        except Exception as _fe:\n'
            '            _fw = f"loi kiem ({type(_fe).__name__})"\n'
            '        if _fw:\n'
            '            if m["miner"] not in _fks_logged:\n'
            '                _fks_logged.add(m["miner"])\n'
            '                try:\n'
            '                    log(f"[direct] fork strict: bo miner {m[\'miner\'][:8]}… — {_fw}")\n'
            '                except Exception:\n'
            '                    pass\n'
            '            return "fork_strict"\n')
patch("kiem miner truoc moi phien", D, [(_k, _kn, 1), (_b, '    _fks_logged = set()\n\n' + _b, 1)],
      [(_b, '    _fks_logged = set()\n\n' + _kb, 1)])
# 23/12: vi giu >= 5 khi mo 2 phien song song, va doc kenh du phong khi explorer 503 (fork_core_guard.py).
_GW = "\n\n# --- fork: giu so du + doc kenh du phong ---\nimport fork_core_guard as _fcg\nrun_step = _fcg.wrap(run_step, fee_per_mult)\n"
_d = open(D, encoding="utf-8").read()
if "def run_step(state" in _d and "def fee_per_mult(" in _d and "import fork_core_guard" not in _d:
    open(D, "w", encoding="utf-8").write(_d.rstrip("\n") + "\n" + _GW)
    print("fork patch: giu so du + doc kenh du phong applied")
else:
    print("::warning title=Fork patch::giu so du + doc kenh du phong: thieu run_step / fee_per_mult — bo qua")
sys.exit(0)
