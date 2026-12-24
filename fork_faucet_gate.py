"""Fork 14/12: chi xin faucet khi han muc 1000 FLOP / 24 gio con du cho khoan 2 x da chi.

Ly do: faucet cap = min(2 x da chi tu lan nhan truoc, cho con trong 24 gio truot), toi thieu 10.
Xin luc gan cham tran thi chi nhan 10 FLOP ma moc "da chi" bi xoa -> mat phan gap doi
(14/12 04:47: da chi 102 FLOP, du kien 204, chi nhan 10). Vi tran 1000/24h la gioi han that,
cho cac khoan cu het 24 gio roi xin du so khong lam giam tong FLOP nhan trong ngay.

Dung chung: may nha (C:/Users/Admin/flop/flop_claim_loop.py import ham hold_until) va bot GitHub
(chay buoc nay truoc "Run signed agent"; giu thi ghi FORK_FAUCET_HOLD=1 vao GITHUB_ENV ->
workflow dat FLOP_FAUCET_ENABLED=off cho luot do). Loi doc explorer / loi bat ky -> GIU (khong xin mu).
"""
import os, sys, time

CAP, FLOOR, MULT, DAY = 100.0, 10.0, 2.0, 24 * 3600   # 17/12: faucet ha tran 1000 -> 100; doc lai moi luot
WALLET = os.environ.get("FORK_WALLET") or "5HqzMyiCkY1yxFB7RBe2xDZrGhdZF3ZZk3RunxGqPnNXzVva"
EXPLORER = "https://testnet.flopscan.io/api/"


WAIT_MAX = float(os.environ.get("FORK_FAUCET_WAIT_H") or "0") * 3600
PART_MIN = 10.0
NEED = 0.5             # 24/12: coc toi thieu phai chi tu lan nhan truoc (minimumRefillSpendFlop 0.425 / 0.85), doc lai tu /limits


def too_little(now, grants, spent):
    """24/12: da nhan trong 24h ma chua chi du muc toi thieu -> faucet chac chan tu choi, dung gui (dot 15 lan vo ich)."""
    return any(now - t < DAY for t, _ in grants) and spent < NEED - 1e-9


def hold_until(now, grants, spent, mult=MULT, cap=None, floor=FLOOR, wait_max=None):
    """grants: [(ts_giay, FLOP)] cac lan faucet cap. spent: FLOP da chi tu lan cap gan nhat.
    Tra None neu nen xin ngay, nguoc lai thoi diem (giay) nen xin lai.

    15/12: tran 1000/24h moi la gioi han that. Giu den khi du cho tron khoan gap doi chi co loi neu
    cho ngan; cho lau (vd 22 gio) thi cho trong cua tran bi bo phi. Mo phong 5 ngay: giu tuyet doi
    ~730 FLOP/ngay, xin phan con trong khi phai cho > 6 gio ~900-1000 FLOP/ngay.
    -> Du cho trong <= WAIT_MAX (6 gio) thi cho; lau hon thi xin ngay phan con trong (>= 10)."""
    cap = CAP if cap is None else cap
    wait_max = WAIT_MAX if wait_max is None else wait_max
    if too_little(now, grants, spent):
        return now + 300              # xem lai o luot sau, khi bot da mo kenh moi
    want = min(cap, max(floor, spent * mult))
    live = sorted((t, a) for t, a in grants if now - t < DAY)
    room = cap - sum(a for _, a in live)
    if room >= want - 0.5:
        return None
    full, part, r = None, None, room
    for t, a in live:                 # cac khoan het 24 gio dan -> tim luc du cho
        r += a
        if part is None and r >= PART_MIN:
            part = t + DAY + 120
        if r >= want - 0.5:
            full = t + DAY + 120
            break
    if full is not None and full - now <= wait_max:
        return full                   # sap du cho tron khoan -> cho
    if room >= PART_MIN:
        return None                   # cho lau -> xin ngay phan con trong, khong bo phi tran
    return part if part is not None else full


def _get(path, params, tries=6):
    import requests
    for _ in range(tries):
        try:
            r = requests.get(EXPLORER + path, params=params, timeout=25)
            if r.status_code == 200:
                return r.json()
        except Exception:
            pass
        time.sleep(5)
    return None


def explorer_grants(now):
    """[(giay, FLOP)] nhan tu faucet trong 24h+ theo explorer; None neu khong doc duoc / chua doc het 24 gio."""
    import flop_agent_claim as fac
    txs, off = [], 0
    while off <= 300:
        j = _get(f"accounts/{WALLET}/transactions", {"limit": 50, "offset": off}, tries=2)      # hong -> da co so du tren chain
        rows = j if isinstance(j, list) else (j or {}).get("data")
        if not isinstance(rows, list):
            return None
        txs += rows
        ts = [int(t.get("timestamp") or 0) // 1000 for t in rows if isinstance(t, dict)]
        if len(rows) < 50 or (ts and min(ts) < now - DAY):
            return [(g["ts"], g["amount"]) for g in fac.incoming_grants(txs, WALLET) if g["amount"] >= 1]
        off += 50
    return None      # chua doc het 24 gio giao dich -> khong biet du han muc -> GIU


def read_state(now):
    """(grants 24h+, da chi tu lan cap gan nhat); None neu khong doc duoc. Explorer hong -> doc so du tren chain."""
    grants = explorer_grants(now)
    if grants is None:
        grants = chain_grants(now)
        if grants is None:
            return None
        print(f"::notice::fork faucet gate: explorer hong -> doc {len(grants)} lan nhan faucet tu so du tren chain")
    if not grants:
        return [], 0.0
    last = max(t for t, _ in grants)
    c = _get("compute-channels", {"agent": WALLET, "limit": 60})
    rows = (c or {}).get("data")
    if not isinstance(rows, list):
        return None
    if len(rows) >= 60 and min(int(x.get("openedAt") or 0) // 1000 for x in rows) >= last:
        return None      # co the con phien cu hon chua doc -> da chi bi thieu -> GIU
    return grants, spent_after(rows, last)


BAD = ("REFUND", "FAIL", "EXPIR", "CANCEL", "REJECT")


def _settled(x):
    try:
        return int((x.get("settlement") or {}).get("timestamp") or 0) // 1000
    except (AttributeError, TypeError, ValueError):
        return 0


def spent_after(rows, last):
    """Lop 3 (than trong): tinh ca phien dang cho (chua PAID) vao so da chi -> du kien lon hon -> cho lau hon,
    khong bao gio xin som. Chi bo phien da hoan/huy."""
    return sum(int(x.get("escrow") or 0) / 1e18 for x in rows if isinstance(x, dict)
               and (int(x.get("openedAt") or 0) // 1000 >= last
                    or _settled(x) > last)      # 24/12: mo truoc, chot sau lan nhan -> faucet cung tinh la da chi
               and not any(b in str(x.get("paymentStatus") or "").upper() for b in BAD))


def refresh_cap(get=None):
    """17/12: faucet ha tran 24h tu 1000 xuong 100 FLOP. Doc tran that tu /limits moi luot; loi -> giu gia tri cu."""
    global CAP, NEED
    try:
        if get is None:
            import requests
            get = requests.get
        r = get("https://faucet.flop.network/limits", timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        j = r.json()
        ag = j.get("agent") or (j.get("faucet") or {}).get("agent") or {}     # 24/12: /limits con co dang long trong "faucet"
        m = float(ag.get("minimumRefillSpendFlop") or 0)
        if m > 0:
            NEED = min(5.0, max(0.5, round(m / 0.85, 3)))
        v = float(ag["rolling24HourCapFlop"])
        if v > 0:
            CAP = v
    except Exception:
        pass
    return CAP


# 23/12: explorer chap chon lam bo phi ~1/3 dot xin (09:40-14:00) du vi dung yen. So vua doc van dung khi so du + nonce cua
# vi tren chain chua doi: moi lan nhan faucet / mo kenh / hoan coc deu doi mot trong hai. Van khong bao gio xin mu.
RPC = os.environ.get("FORK_RPC_URL") or "https://testnet.flop.network"
STATE_MAX, QUIET_BLOCKS = 3 * 3600, 200          # dung lai toi da 3 gio; chi luu khi vi yen >= 200 khoi (~5 phut, explorer da kip)


def _state_file():
    import hashlib, tempfile
    d = hashlib.sha256(os.path.dirname(os.path.abspath(__file__)).encode()).hexdigest()[:12]
    return os.path.join(tempfile.gettempdir(), f"fork_faucet_state_{d}.json")


def _account_key(addr):
    import hashlib
    n = 0
    for c in addr:
        n = n * 58 + "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz".index(c)
    pk = n.to_bytes(35, "big")[1:33]
    return ("0x26aa394eea5630e07c48ae0c9558cef7b99d880ec681799c0cf30e8886371da9"
            + hashlib.blake2b(pk, digest_size=16).hexdigest() + pk.hex())


def _rpc(method, *params):
    import requests
    for _ in range(3):
        try:
            j = requests.post(RPC, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": list(params)}, timeout=8).json()
            if isinstance(j, dict) and j.get("result") is not None:
                return j["result"]
        except Exception:
            pass
        time.sleep(1)
    return None


def _rpc_many(method, plist):
    """Hoi nhieu lan trong mot yeu cau (JSON-RPC batch, 40 muc/goi). Thieu muc nao -> ValueError."""
    import requests
    out = []
    for i in range(0, len(plist), 40):
        part = plist[i:i + 40]
        req = [{"jsonrpc": "2.0", "id": k, "method": method, "params": list(p)} for k, p in enumerate(part)]
        for t in range(4):
            try:
                j = requests.post(RPC, json=req, timeout=15).json()
                got = {x["id"]: x.get("result") for x in j} if isinstance(j, list) else {}
                if all(isinstance(got.get(k), str) for k in range(len(part))):
                    out += [got[k] for k in range(len(part))]
                    break
            except Exception:
                pass
            time.sleep(1 + t)
        else:
            raise ValueError("rpc")
    return out


def wallet_mark(back=0):
    """Du lieu tai khoan (nonce + so du) tai khoi dau - back, dang chuoi; None neu khong doc duoc."""
    try:
        h = _rpc("chain_getHeader")
        b = _rpc("chain_getBlockHash", int(h["number"], 16) - back)
        v = _rpc("state_getStorage", _account_key(WALLET), b) if isinstance(b, str) else None
        return v if isinstance(v, str) and len(v) > 40 else None
    except Exception:
        return None


CHAIN_BACK, CHAIN_RES, OPEN_COST, GRANT_MIN = 62000, 30, 2.5, 5.0
TS_KEY = "0xf0c365c3cf59d671eb72da0e7a4113c49f1f0515f462cdcf84e0f1d6045dfcbb"     # timestamp.now


def _le(hexv, a, b):
    return int.from_bytes(bytes.fromhex(hexv[2:])[a:b], "little")


def _chain_cache(new=None):
    """Doc / ghi ket qua quet chain gan nhat (tep tam, khong co bi mat)."""
    import json
    p = _state_file() + ".chain"
    try:
        if new is not None:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(new, f)
            return new
        c = json.load(open(p, encoding="utf-8"))
        return c if c["wallet"] == WALLET and len(c["acc"]) == 2 and int(c["head"]) > 0 and c["at"] and c["grants"] is not None else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def chain_grants(now, read=None, head=None, stamp=None, cache=True):
    """Lan nhan faucet 24h+ tu lich su so du tren chain (chia doi). Nonce chi tang va so du chi giam khi nonce tang, nen hai
    dau giong nhau = o giua khong co gi. Lenh cua vi trong cung doan: cong bu OPEN_COST moi lenh (tinh du, than trong).
    Thieu bat ky lan doc nao -> None (GIU)."""
    try:
        head = int(_rpc("chain_getHeader")["number"], 16) if head is None else head
        key = _account_key(WALLET)

        def at(bs, k):
            return _rpc_many("state_getStorage", [(k, h) for h in _rpc_many("chain_getBlockHash", [(b,) for b in bs])])

        read_all = ((lambda bs: [read(b) for b in bs]) if read else
                    (lambda bs: [(_le(v, 0, 4), _le(v, 16, 32) / 1e18) for v in at(bs, key)]))
        stamp = stamp or (lambda b: _le(at([b], TS_KEY)[0], 0, 8) / 1000)
        old = _chain_cache() if cache else None
        if old and 0 < head - old["head"] < CHAIN_BACK and now - old["at"] < DAY:      # qua khu khong doi: chi doc phan moi
            seen = {old["head"]: tuple(old["acc"])}
            out = [(float(t), float(a)) for t, a in old["grants"] if t > now - 2 * DAY]
            todo = []
        else:
            lo = max(1, head - CHAIN_BACK)
            if stamp(lo) > now - DAY:
                return None
            seen, todo, out = {}, [lo], []
        safe = head - 20                          # chi luu toi khoi da chac chan (khong bi dao nguoc)
        todo += [b for b in (safe, head) if b not in seen and b > min([*seen, *todo])]
        while todo:
            seen.update(zip(todo, read_all(todo)))
            ks = sorted(seen)
            todo = [(a + b) // 2 for a, b in zip(ks, ks[1:]) if seen[a] != seen[b] and b - a > CHAIN_RES]
        for a, b in zip(ks, ks[1:]):
            got = seen[b][1] - seen[a][1] + OPEN_COST * (seen[b][0] - seen[a][0])
            if got >= GRANT_MIN:
                out.append((stamp(a), round(got, 3)))
            if b == safe:
                done = list(out)
        if cache and safe in seen:
            _chain_cache({"wallet": WALLET, "at": now, "head": safe, "acc": seen[safe], "grants": done})
        return out
    except Exception:
        return None


def state(now):
    """read_state, nhung dung lai so da doc khi chain chung minh vi chua doi. None = khong biet -> GIU."""
    import json
    mark = wallet_mark()
    if mark:
        try:
            c = json.load(open(_state_file(), encoding="utf-8"))
            if c["wallet"] == WALLET and c["mark"] == mark and 0 <= now - c["at"] < STATE_MAX:
                return [(float(t), float(a)) for t, a in c["grants"]], float(c["spent"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
    st = read_state(now)
    if st is not None and mark and wallet_mark(QUIET_BLOCKS) == mark:
        try:
            with open(_state_file(), "w", encoding="utf-8") as f:
                json.dump({"wallet": WALLET, "mark": mark, "at": now, "grants": st[0], "spent": st[1]}, f)
        except OSError:
            pass
    return st


def main():
    now = time.time()
    refresh_cap()
    st = state(now)
    if st is None:   # Lop 2: khong biet han muc -> GIU (an toan), luot 5 phut sau doc lai
        print("::warning::fork faucet gate: khong doc duoc explorer -> GIU luot nay (khong xin mu)")
        hold()
        return
    grants, spent = st
    used = sum(a for t, a in grants if now - t < DAY)
    h = hold_until(now, grants, spent, cap=CAP)
    want = min(CAP, max(FLOOR, spent * MULT))
    if h is None:
        print(f"::notice::fork faucet gate: da nhan {used:.0f}/{CAP:.0f} trong 24h, du kien {want:.0f}, "
              f"se nhan ~{min(want, CAP - used):.0f} -> xin")
        return
    when = time.strftime("%d/%m %H:%M", time.gmtime(h + 7 * 3600))
    if too_little(now, grants, spent):
        print(f"::notice::fork faucet gate: moi chi {spent:.2f} FLOP tu lan nhan truoc (can {NEED:g}) -> GIU, chua xin")
        hold()
        return
    print(f"::notice::fork faucet gate: da nhan {used:.0f}/{CAP:.0f} trong 24h, con {CAP - used:.0f} < du kien "
          f"{want:.0f} -> GIU, xin luc {when} (gio VN)")
    hold()


def claim_check(now):
    """Kiem lai NGAY LUC XIN (14/12 20:16: cong chay dau luot thay 'chua chi' -> cho xin; trong luot bot mo phien 173.72
    FLOP roi moi xin -> faucet chi con cho 88, mat ~259 FLOP phan gap doi). Tra (ok, ly do, giu_toi|None)."""
    refresh_cap()
    st = state(now)
    if st is None:
        return False, "khong doc duoc explorer -> GIU", now + 300
    grants, spent = st
    used = sum(a for t, a in grants if now - t < DAY)
    want = min(CAP, max(FLOOR, spent * MULT))
    h = hold_until(now, grants, spent, cap=CAP)
    if h is None:
        return True, f"da nhan {used:.0f}/{CAP:.0f}, du kien {want:.0f}, se nhan ~{min(want, CAP - used):.0f} -> xin", None
    if too_little(now, grants, spent):
        return False, f"moi chi {spent:.2f} FLOP tu lan nhan truoc (can {NEED:g}) -> GIU", h
    return False, f"da nhan {used:.0f}/{CAP:.0f}, con {CAP - used:.0f} < du kien {want:.0f} -> GIU", h


def hold():
    env = os.environ.get("GITHUB_ENV")
    if env:
        with open(env, "a", encoding="utf-8") as f:
            f.write("FORK_FAUCET_HOLD=1\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # khong lam hong luot chay; khong ro han muc -> GIU
        print(f"::warning::fork faucet gate loi {type(e).__name__}: {e} -> GIU luot nay")
        hold()
    sys.exit(0)
