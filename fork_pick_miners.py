"""Fork: moi luot tu chon miner tot nhat tu fork_miner_pool.txt.

17/12 (chu vi chot): chi giu miner dat luat fork_strict.py (>= 90% PAID trong 50 kenh hoan tat gan nhat cua toan mang,
10 kenh hoan tat gan nhat khong het han, co PAID trong 60 phut qua, info-proof ready), xep hang theo ti le do. Bo them
miner khong co offer, model qwen3-32B, cap 0 > 30%, hoac vua de phien cua vi het han. Ghi `miners=` vao GITHUB_OUTPUT
(1 miner dat cung ghi); khong miner nao dat / loi -> khong ghi, workflow dung danh sach co dinh nhung loi bot (fork_patch
"kiem miner truoc moi phien") van chan moi miner khong dat luat.
"""
import os, re, sys, time, secrets
from concurrent.futures import ThreadPoolExecutor
import requests

import fork_long_group
import fork_strict

EXP = "https://testnet.flopscan.io/api"
MB = "https://mailbox.testnet.flop.network/api/session-offers"
# 20/12: mailbox chinh 502 ca buoi -> khong miner nao co offer -> agent dung yen. FLOPMesh giu ban sao offer DA KY cua
# miner (cung dang {offer, minerSignature}); chu ky do chain kiem khi mo kenh nen ban sao khong gia duoc offer.
MB_MIRROR = "https://flopmesh.com/api/session-offers"
_FEED = {}


def offer_feed():
    """Base URL nguon offer cho luot nay: mailbox chinh neu tra du lieu, khong thi ban sao FLOPMesh, khong thi ''."""
    if "v" not in _FEED:
        _FEED["v"] = ""
        for base, url in (("https://mailbox.testnet.flop.network", MB), ("https://flopmesh.com", MB_MIRROR)):
            try:
                r = requests.get(url, params={"limit": 1}, timeout=15)
                if r.ok and (r.json().get("data") or []):
                    _FEED["v"] = base
                    break
            except (requests.RequestException, ValueError):
                pass
    return _FEED["v"]
TOP, BUDGET = int(os.environ.get("FORK_PICK_TOP", "40")), int(os.environ.get("FORK_PICK_BUDGET") or 230)   # 26/12: kho 229 -> 305 miner, giu toi 40 (truoc 25)
WALLET = os.environ.get("FORK_WALLET", "5HqzMyiCkY1yxFB7RBe2xDZrGhdZF3ZZk3RunxGqPnNXzVva")
BAN_H = fork_strict.BAN_H   # miner de phien CUA VI NAY het han -> nghi BAN_H gio
EXCLUDE_MODELS = [x.strip().lower() for x in (os.environ.get("FORK_EXCLUDE_MODELS") or "qwen3-32b").split(",") if x.strip()]
T0 = time.time()


def get(url, **q):
    # 21/12: FLOPScan chap chon tra loi o lan 2-8, va co luc tra 200 kem {"error": ...} -> truoc day coi la "khong co
    # kenh" va loai im lang gan het miner (luot 09:30, 11:35: 0 miner). Thu 6 lan cach 3 s, chi nhan JSON hop le.
    for _ in range(int(os.environ.get("FORK_PICK_READ_TRIES") or 6)):
        if time.time() - T0 > BUDGET: return None
        try:
            r = requests.get(url, params=q, timeout=15)
            if r.ok:
                j = r.json()
                if fork_strict.valid(j): return j
        except (requests.RequestException, ValueError): pass
        time.sleep(3)
    return None


def live(a, host, allow_empty=False):
    """Kiem TRUC TIEP ngay luc nay (khong cache): endpoint info-proof ready + model, offer da ky tren mailbox co
    coc toi thieu <= tran an toan. Dat -> slug model, khong -> None. Dung cho ca duong FLOPScan va duong du phong."""
    try:
        p = requests.post(f"https://{host}/session/info-proof", json={"challenge": secrets.token_hex(32)}, timeout=12).json()
        slug = ((p.get("model_identity") or {}).get("registry_model") or "").lower()
        if not p.get("ready") or not slug: return None
        if any(x in slug for x in EXCLUDE_MODELS): return None   # chu vi 16/12: bo het miner qwen3-32B
    except (requests.RequestException, ValueError, AttributeError): return None
    feed = offer_feed()
    if not feed: return slug if a in hicap() else None
    offers = [o for o in ((get(feed + "/api/session-offers", miner=a, limit=20) or {}).get("data") or [])
              if (o.get("offer") or {}).get("miner") == a and o.get("minerSignature")]
    # 22/12: mailbox chinh hay 503, ban sao FLOPMesh thieu offer cua miner ngoai FLOPMesh -> chi 3/20 miner uu tien lot vao.
    # Loi bot tu xin offer THANG tu miner (va kiem coc) -> nhom cong suat cao da cham dat thi cho qua buoc nay.
    # 24/12 21:06: 41 miner dat luat nhung 22 (co 8 miner cap 39-59 nghin) bi loai chi vi DUNG GIAY nay chua co offer: offer 1 FLOP
    # bi gianh trong vai giay roi dang lai. allow_empty -> giu, xep sau miner dang co offer; loi hoi lai offer (fork_patch).
    if not offers:
        if a in hicap(): return slug
        if not allow_empty: return None
        NO_OFFER.add(a)
        return slug
    # 19/12 chu vi: coc theo muc miner doi (offer), chi bo miner doi qua tran an toan FLOP_DIRECT_MAX_FLOP.
    try:
        mins = [int((o.get("offer") or {}).get("minEscrow") or 0) / 1e18 for o in offers]
        if mins: ESC[a] = min(mins)
        if mins and min(mins) > float(os.environ.get("FLOP_DIRECT_MAX_FLOP") or 1) + 1e-9: return None
    except (TypeError, ValueError):
        pass
    return slug


def score(line):
    a, host = line.split()[:2]
    slug = live(a, host, allow_empty=True)
    if not slug: return None
    rows = fork_strict.fetch(a, get=get, budget_end=T0 + BUDGET - 10) or []
    if not rows and a in NO_OFFER: return None      # khong doc duoc lich su LAN khong co offer -> khong giu
    if not rows:
        # 20/12: FLOPScan 503 o tung miner tung loai gan het miner moi luot. Miner trong bang top 20 (lich su settle tu
        # FLOPScan, <= SNAP_MAX_H gio) va vua qua kiem truc tiep (endpoint + model + offer) -> giu, xep SAU miner doc duoc.
        snap = snapshot_rank().get(a)
        if snap is None or model_size(f"x x {slug}") < MIN_MODEL_B: return None
        mh = "0x4f8fcb1427199f8eaeaab751b6df123366a5792d021a695223c2c78e9e2634ce" if slug == "qwen/qwen3-14b" else ""
        if not mh: return None
        SNAP_ONLY.add(a)
        return 0.5 - snap / 1000, 0, f"{a} https://{host} {slug} {mh}"
    # Kenh moi nhat co cap 0 (miner khong the settle): >30% -> bo (giong kiem cua loi bot, nhung kiem TRUOC khi coc lon).
    cap0 = sum(int(c.get("capGflopsPerSec") or 0) == 0 for c in rows[:100]) / len(rows[:100])
    # 18/12 "lam theo vi top": vi dung dau rai kenh tren miner flopmesh co ~50% kenh cap 0 (khong settle, coc hoan sau
    # timeout, mat phi). Noi 30% -> 40%: 18/12 15:30 loi bot tu bo miner co ~42% kenh cap 0 ("114/200 ... cap 0, thu
    # miner khac") -> chon miner tren muc do chi phi lan trong luot; giu khop voi loi.
    if cap0 > float(os.environ.get("FORK_CAP0_MAX") or "0.40"): return None
    mh = rows[0].get("modelHash", "")
    rate, why = fork_strict.judge(rows, time.time() * 1000)
    if rate is None and long_ok(a, rows):
        rate, why = fork_strict.judge(rows, time.time() * 1000, fork_strict.GROUP_RATE)
        if rate is not None: LONG_ONLY.add(a)
    if rate is None:
        print(f"[fork pick] bo {host}: {why}"); return None
    if not re.fullmatch(r"0x[0-9a-f]{64}", mh): return None
    if fork_strict.top_tier(rows, time.time() * 1000):
        TOP_TIER.add(a)
    # 20/12 chu vi "it G_n 1 phien": G_n kenh ~ cap (GFLOPS/s) x thoi gian chay. Do 16:20-21:30: cap ~3-5k -> toi da
    # 1.4M G_n; cap >= 14k -> 2.6-6.9M. Ghi cap trung vi (kenh cap > 0 gan day) de xep miner cap cao len truoc.
    caps = sorted(int(c.get("capGflopsPerSec") or 0) for c in rows[:20] if int(c.get("capGflopsPerSec") or 0) > 0)
    CAP[a] = caps[len(caps) // 2] if caps else 0
    # 21/12 "G_n toi da nhu ban chinh": cung cap ~14k, kenh chay du luot ~5.4M G_n, dung som ~3.1M. Ghi G_n trung vi cac
    # kenh PAID gan day cua miner (moi agent) -> miner hay chay du luot duoc thu truoc.
    gns = sorted(int(c.get("aggregateGn") or 0) for c in rows[:40]
                 if str(c.get("paymentStatus") or "").upper() == "PAID" and int(c.get("aggregateGn") or 0) > 0)
    GN[a] = gns[len(gns) // 2] if gns else 0
    why = fork_strict.size_reason(rows)   # 21/12 chu vi: chi qwen3-14B, bo miner cap thap (1 luot/kenh)
    if why:
        print(f"[fork pick] bo {host}: {why}"); return None
    return rate, last_paid(rows), f"{a} https://{host} {slug} {mh}"


LONG_ONLY = set()        # 28/12 chu vi: miner nhom nhieu luot PAID 70-80%, chi duoc mo phien >= 12 luot (loi bot kiem lai)


def long_ok(a, rows):
    """Miner thuoc nhom, muc 70% dang bat, va toc do that du cho >= 12 luot."""
    lg = fork_long_group
    try:
        timeout = float(os.environ.get("FLOP_DIRECT_TIMEOUT_SEC") or os.environ.get("FORK_TIMEOUT_SEC") or 4500)
        return (a in GROUP and fork_strict.floor_rate(a, lg.MIN_TURNS) < fork_strict.MIN_RATE
                and lg.turns_for(fork_strict.pace_of(rows), 2400, timeout) >= lg.MIN_TURNS)
    except Exception:
        return False


NO_OFFER = set()         # 24/12: miner chua co offer luc quet (van phai dat du luat PAID / cap / ready)
ESC = {}                 # 24/12: coc toi thieu miner doi (offer da ky dang hieu luc)


def esc_rank(a):
    """Chu vi 24/12 "uu tien mo phien voi miner coc thap": thap truoc, theo nac 0.1 FLOP; khong doc duoc offer -> xep sau."""
    return round(ESC[a], 1) if a in ESC else 9.0


def escrow_budget():
    """Coc lon nhat vi tra duoc luc nay (sau 5 FLOP giu lai + phi mo + tip); khong doc duoc -> None."""
    try:
        import fork_fee_mode as fm
        bal, m = fm.read_balance(), fm.read_mult()
        if bal is None or m is None:
            return None
        tip = os.environ.get("FLOP_DIRECT_OPEN_TIP") or "0.15"
        return float(bal) - float(fm.reserve(m)) - float(fm.CORE_OPEN_PER_MULT * m) - float(tip)
    except Exception as e:
        print(f"[fork pick] khong tinh duoc coc vi tra noi: {e!r}")
        return None


def affordable_first(got, budget):
    """24/12: loi dung ca luot khi gap miner doi coc cao hon so du -> miner vi tra noi len truoc, chua ro coc o giua, dat
    qua xep cuoi. Khong bo miner nao, giu thu tu cu trong tung nhom. Khong miner nao tra noi -> de nguyen."""
    def group(x):
        a = x[2].split()[0]
        return 1 if a not in ESC else 0 if max(ESC[a], 0.5) <= budget + 1e-9 else 2
    if budget is None or not any(group(x) == 0 for x in got):
        return got
    return sorted(got, key=group)


def order_key(x, pref):
    """Bac chat luong giu nguyen (14B, cap >= HIGH_CAP); trong cung bac: nhom nhieu luot (28/12) -> coc thap -> G_n -> nhom uu tien -> ti le PAID."""
    a = x[2].split()[0]
    return (-model_size(x[2]), -(CAP.get(a, 0) >= HIGH_CAP), -(a in GROUP and CAP.get(a, 0) >= HIGH_CAP), esc_rank(a), -(GN.get(a, 0) // 1_000_000),
            pref.get(a, 999), -x[0], -x[1])


GROUP = set(fork_long_group.members())   # 28/12 chu vi: nhom uu tien mo nhieu luot
CAP = {}                 # 20/12: cap trung vi cua miner (tu FLOPScan)
GN = {}                  # 21/12: G_n trung vi cac kenh PAID gan day cua miner
HIGH_CAP = int(os.environ.get("FORK_HIGH_CAP") or 14000)   # 22/12: 7 luot can cap >= 14k (10M G_n); cap 11.8k chi 3.9M


SNAP_ONLY = set()  # 20/12: miner giu nho bang top 20 khi FLOPScan loi o miner do
_SNAP = {}


def snapshot_rank(now=None):
    """{dia chi: thu hang} cac miner source=explorer trong fork_prefer_miners.json neu bang <= SNAP_MAX_H gio; khong -> {}."""
    if "v" not in _SNAP:
        import json
        try:
            j = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fork_prefer_miners.json"), encoding="utf-8"))
        except (OSError, ValueError):
            j = {}
        fresh = ((now or time.time()) - float(j.get("lastOk") or 0)) / 3600 <= float(os.environ.get("FORK_FALLBACK_SNAPSHOT_H") or 24)
        # 21/12: chi giu miner tra >= SNAP_MIN_PAID (50%) phien 24h. m57/m59/m60.flopmesh (18-20%, ~80% kenh cap 0) bi loi
        # tu choi ("zero cap") -> FLOPScan loi la bot khong con miner nao; giu antju/anguschen/nordgpu (52-82%).
        mp = float(os.environ.get("FORK_SNAP_MIN_PAID") or 0.5)
        ok = [m for m in (j.get("miners") or []) if fresh and m.get("source") == "explorer"
              and (m.get("paid24h") or 0) >= mp * (m.get("sessions24h") or 1)]
        _SNAP["v"] = {m["address"]: i for i, m in enumerate(ok)}
    return _SNAP["v"]


TOP_TIER = set()   # 19/12: miner dat bac chat (>= 85%, 0 het han / 10 kenh, PAID trong 60 phut)


def last_paid(rows):
    """Gio PAID moi nhat (ms) -- de xep cac miner cung ti le."""
    return max((int(c.get("updatedAt") or c.get("openedAt") or 0) for c in rows if c.get("paymentStatus") == "PAID"), default=0)


STUCK_MIN, REPEAT_BAN_H, failed_for_us = fork_strict.STUCK_MIN, fork_strict.REPEAT_BAN_H, fork_strict.failed_for_us


def bad_for_us():
    """Miner can tam bo theo lich su kenh cua chinh vi nay (moi kenh hong mat ~1.1 FLOP phi + khoa coc)."""
    rows = (get(f"{EXP}/compute-channels", agent=WALLET, limit=100) or {}).get("data") or []
    return failed_for_us(rows, time.time() * 1000)


MIN_MODEL_B = float(os.environ.get("FORK_MIN_MODEL_B") or 14)


def hicap(path=None):
    """Tap dia chi nhom cong suat cao (group=hicap) trong fork_prefer_miners.json; loi -> rong."""
    import json
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "fork_prefer_miners.json")
    try:
        return {m["address"] for m in json.load(open(path, encoding="utf-8")).get("miners") or [] if m.get("group") == "hicap"}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return set()


def preferred(path=None):
    """{dia chi: thu hang} tu fork_prefer_miners.json; loi / khong co -> {} (bo chon chay nhu cu)."""
    import json
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "fork_prefer_miners.json")
    try:
        return {m["address"]: i for i, m in enumerate(json.load(open(path, encoding="utf-8")).get("miners") or [])}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def model_size(entry):
    """Ty tham so (B) tu slug "qwen/qwen3-14b" trong dong miner; khong ro -> 0."""
    m = re.search(r"(\d+(?:\.\d+)?)b\b", (entry.split()[2:3] or [""])[0].lower())
    return float(m.group(1)) if m else 0.0


SS58 = re.compile(r"5[1-9A-HJ-NP-Za-km-z]{47}")
FLOPMESH = os.environ.get("FORK_FLOPMESH_URL") or "https://flopmesh.com"
SNAP_MAX_H = float(os.environ.get("FORK_FALLBACK_SNAPSHOT_H") or 24)


def norm_ss58(a):
    """Chuan hoa SS58 (bo khoang trang, kiem dang + giai ma duoc); sai -> ''."""
    a = (a or "").strip()
    if not SS58.fullmatch(a): return ""
    try:
        import flop_gateway
        flop_gateway.account_pubkey(a)
    except Exception:
        return ""
    return a


def flopmesh_miners(get_json=None):
    """{ss58: {endpoint, model, ready, slots, latency, minEscrow}} tu FLOPMesh /api/miners (cong khai); loi -> {}."""
    get_json = get_json or (lambda u: requests.get(u, timeout=10, headers={"User-Agent": "technocore-fork"}).json())
    try:
        d = get_json(f"{FLOPMESH}/api/miners?all=1").get("data") or []   # 27/12: khong co all=1 chi tra 101/2369 miner
    except Exception:
        return {}
    out = {}
    for m in d:
        a = norm_ss58(m.get("miner"))
        if not a or not str(m.get("endpoint") or "").startswith("https://"): continue
        out[a] = {"endpoint": m["endpoint"].rstrip("/"), "model": str(m.get("model") or "").lower(),
                  "ready": bool(m.get("ready")) and not m.get("gasPaused"), "slots": int(m.get("capacity_free_slots") or 0),
                  "latency": float(m.get("latencyMs") or 9e9), "minEscrow": float(m.get("minEscrowFlop") or 0)}
    return out


EXTRA_MAX = int(os.environ.get("FORK_POOL_EXTRA") or 80)
HOST = re.compile(r"(?=.*[a-z])[a-z0-9-]+(\.[a-z0-9-]+)+")       # chi ten mien, khong IP / cong / duong dan


def directory_extra(pool_lines, mesh=None, cap=None):
    """27/12: khong mo duoc kenh nao 08:30-14:30 du vi 21 FLOP: kho tinh chi co 41/100 miner dang nhan coc <= 1.15 FLOP.
    Them (khong thay) vao kho cac miner 14B trong danh ba cong khai FLOPMesh dang ready va doi coc <= tran, con nhieu cho truoc.
    Chi mo rong noi TIM: moi miner van qua het live() + luat PAID / cap / model nhu miner trong kho; loi bot con kiem
    endpoint dung khoa cua miner. Danh ba loi -> [] (chay kho nhu cu)."""
    cap = float(os.environ.get("FLOP_DIRECT_MAX_FLOP") or 1) if cap is None else cap
    have = {l.split()[0] for l in pool_lines if l.split()}
    mesh = flopmesh_miners() if mesh is None else mesh
    out = []
    for a, m in mesh.items():
        host = m["endpoint"][8:].lower()
        if (a in have or not m["ready"] or not 0 < m["minEscrow"] <= cap + 1e-9 or not HOST.fullmatch(host)
                or model_size(f"x x {m['model']}") < MIN_MODEL_B or any(x in m["model"] for x in EXCLUDE_MODELS)):
            continue
        out.append((-m["slots"], m["minEscrow"], f"{a} {host}"))
    return [l for _, _, l in sorted(out)[:EXTRA_MAX]]


def fallback_pick(pool_lines, snap=None, mesh=None, live_fn=None, now=None):
    """FLOPScan loi het 12 lan -> chon tu nguon du phong. Lich su settle: bang top 20 (fork_prefer_miners.json, tinh
    tu FLOPScan, <= SNAP_MAX_H gio). Kiem truc tiep moi miner (endpoint + model + offer da ky) ngay luc nay; FLOPMesh
    them do tre / cho trong de xep. Khong xac minh duoc -> bo. Tra [(gn/h, 0, entry)] da xep."""
    import json
    now = now or time.time()
    if snap is None:
        try:
            snap = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fork_prefer_miners.json"), encoding="utf-8"))
        except (OSError, ValueError):
            snap = {}
    age_h = (now - float(snap.get("lastOk") or 0)) / 3600
    if age_h > SNAP_MAX_H:
        print(f"::warning::fork pick du phong: bang top 20 cu {age_h:.1f}h (> {SNAP_MAX_H:g}h) -> khong xac minh duoc lich su settle, khong mo phien")
        return []
    mesh = flopmesh_miners() if mesh is None else mesh
    hosts = {}
    for l in pool_lines:
        p = l.split()
        if len(p) >= 2 and norm_ss58(p[0]): hosts[p[0]] = p[1].replace("https://", "").strip("/")
    live_fn = live_fn or live
    got = []
    for m in snap.get("miners") or []:
        a = norm_ss58(m.get("address"))
        if not a or m.get("source") != "explorer" or a not in hosts: continue
        info = mesh.get(a)
        if info and (not info["ready"] or info["slots"] < 1): continue          # FLOPMesh: khong san sang / het cho
        slug = live_fn(a, hosts[a])
        if not slug or model_size(f"x x {slug}") < MIN_MODEL_B: continue
        if info and info["model"] and info["model"] != slug: continue           # model lech giua hai nguon -> bo
        mh = m.get("modelHash") or ""
        if not re.fullmatch(r"0x[0-9a-f]{64}", mh):
            mh = "0x4f8fcb1427199f8eaeaab751b6df123366a5792d021a695223c2c78e9e2634ce" if slug == "qwen/qwen3-14b" else ""
        if not mh: continue
        got.append((float(m.get("gnPerHour") or 0), -(info["latency"] if info else 9e9), f"{a} https://{hosts[a]} {slug} {mh}"))
    got.sort(key=lambda x: (-x[0], -x[1]))
    return got


def main():
    if not fork_strict.explorer_up():
        pool_lines = [l for l in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fork_miner_pool.txt"), encoding="utf-8")
                      if l.strip() and not l.startswith("#")]
        got = fallback_pick(pool_lines)
        st = fork_strict.STATS
        print(f"::notice::fork pick: FLOPScan loi {st['tries']} lan (cho {st['waited']:.0f} s); nguon du phong: bang top 20 + FLOPMesh + kiem truc tiep -> "
              + (", ".join(e.split()[1][8:] for _, _, e in got[:TOP]) or "khong miner nao xac minh duoc -> khong mo phien"))
        out = os.environ.get("GITHUB_OUTPUT")
        if got and out:
            with open(out, "a", encoding="utf-8") as f:
                f.write("miners=" + "; ".join(e for _, _, e in got[:TOP]) + "\n")
                f.write("fallback_ok=" + ",".join(e.split()[0] for _, _, e in got[:TOP]) + "\n")
                if offer_feed() and offer_feed() != "https://mailbox.testnet.flop.network": f.write("offer_feed=" + offer_feed() + "\n")
        return
    pool = [l for l in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fork_miner_pool.txt"), encoding="utf-8")
            if l.strip() and not l.startswith("#")]
    extra = directory_extra(pool)
    with ThreadPoolExecutor(24) as ex:
        got = [x for x in ex.map(score, pool + extra) if x]
    if extra:
        new = {l.split()[0] for l in extra}
        ok = [e.split()[1][8:] for _, _, e in got if e.split()[0] in new]
        print(f"::notice::fork pick: them {len(extra)} miner coc thap tu danh ba, {len(ok)} dat luat" + (": " + ", ".join(ok[:8]) if ok else ""))
    # 17/12: voucher = aggregateGn x 2e-8, Gn ~ 2 x so tham so model x token -> cung coc 2 FLOP, miner 14B cho ~3.5x
    # voucher so voi 4B. Moi miner trong `got` da dat luat chat (>= 90% PAID) -> uu tien model LON truoc, roi ti le PAID.
    # 18/12 chu vi: nhom uu tien tu fork_rank_miners.py (moi 4 gio, >= 1000 phien/24h, >= 80% agent khac nhau, xep Gn/gio).
    # Chi doi THU TU: moi miner van phai qua het kiem tra (luat PAID, cap 0, offer, ready, model) nhu cu.
    pref = preferred()
    pref = {**{a: 900 + i for i, a in enumerate(fork_long_group.members())}, **pref}
    lg = [e.split()[1][8:] for _, _, e in got if e.split()[0] in GROUP]
    print(f"::notice::fork pick: nhom nhieu luot: {len(lg)}/{len(GROUP)} miner dat luat luc nay ({sum(e.split()[0] in LONG_ONLY for _, _, e in got)} nho muc "
          f"{fork_strict.GROUP_RATE:.0%}, chi phien >= {fork_long_group.MIN_TURNS} luot)" + (": " + ", ".join(lg[:8]) if lg else ""))
    got.sort(key=lambda x: order_key(x, pref))
    low = [f"{e.split()[1][8:]} {ESC[e.split()[0]]:.2f}" for _, _, e in got[:8] if e.split()[0] in ESC]
    if low:
        print("::notice::fork pick: miner coc thap xep truoc (FLOP toi thieu): " + ", ".join(low))
    top_gn = [f"{e.split()[1][8:]} {GN.get(e.split()[0], 0) / 1e6:.1f}M" for _, _, e in got[:6] if GN.get(e.split()[0])]
    if top_gn:
        print("::notice::fork pick: G_n trung vi/kenh PAID (xep truoc): " + ", ".join(top_gn))
    hc = [e.split()[1][8:] for _, _, e in got if CAP.get(e.split()[0], 0) >= HIGH_CAP]
    if hc:
        print(f"::notice::fork pick: {len(hc)} miner cap cao (>= {HIGH_CAP}) xep truoc (G_n/kenh ~2-4 lan): " + ", ".join(hc[:8]))
    if pref:
        n = sum(1 for x in got if x[2].split()[0] in pref)
        print(f"::notice::fork pick: {n}/{len(got)} miner dat chuan nam trong nhom uu tien ({len(pref)} miner)")
    # 17/12 12:47: cung coc 2 FLOP, miner 4B chi do 38k Gn (0.00077 voucher); 14B ~3.5x. FLOP faucet chi 100/ngay ->
    # khong tieu FLOP vao model nho: chi giu miner >= FORK_MIN_MODEL_B (mac dinh 14). Khong co -> luot nay khong mo phien.
    small = [x for x in got if model_size(x[2]) < MIN_MODEL_B]
    if small:
        print("::notice::fork pick: bo model nho (<" + f"{MIN_MODEL_B:g}B): " + ", ".join(x[2].split()[1][8:] for x in small))
        got = [x for x in got if model_size(x[2]) >= MIN_MODEL_B]
    bad = bad_for_us()
    keep = [x for x in got if x[2].split()[0] not in bad]
    if len(keep) < len(got) and keep:
        print("::notice::fork pick: tam bo " + ", ".join(x[2].split()[1][8:] for x in got if x not in keep) + f" (lam hong kenh cua vi: nghi {BAN_H:g}h, lap lai thi {REPEAT_BAN_H:g}h)")
        got = keep
    # 25/12: miner vua lam hong lenh mo cua vi (het cho) -> nghi 2/6/24 gio; loi bot cung chan (fork_strict.reason)
    fails = fork_strict.own_open_fails()
    out_ = [x for x in got if x[2].split()[0] in fails]
    if out_:
        print("::notice::fork pick: tam bo " + ", ".join(f"{x[2].split()[1][8:]} ({fails[x[2].split()[0]]})" for x in out_))
        got = [x for x in got if x not in out_]
    # 19/12 chu vi: chi dung bac chat neu co; khong co -> ha xuong bac san (>= 80%, <= 1 het han, PAID trong 120 phut).
    # 20/12 chu vi "mo kenh lien tuc": KHONG bo bac san nua -- bac chat dung truoc, bac san xep sau (them lua chon khi
    # miner dau bang kin cho / tranh offer). Moi miner van >= bac san (80%, <= 1 het han, PAID trong 120 phut).
    top = [x for x in got if x[2].split()[0] in TOP_TIER]
    if top:
        print(f"::notice::fork pick: {len(top)} miner dat bac chat (>= {fork_strict.TOP_RATE:.0%}, 0 het han/{fork_strict.CLEAN} kenh, PAID trong {fork_strict.TOP_FRESH_SEC // 60} phut), "
              f"{len(got) - len(top)} miner bac san xep sau")
        got = top + [x for x in got if x[2].split()[0] not in TOP_TIER]
    elif got:
        print(f"::notice::fork pick: khong miner nao dat bac chat -> ha xuong bac san (>= {fork_strict.MIN_RATE:.0%}, <= {fork_strict.MAX_BAD} het han/{fork_strict.CLEAN} kenh, PAID trong {fork_strict.FRESH_SEC // 60} phut)")
    budget = escrow_budget() if got else None
    order = affordable_first(got, budget)
    if order != got:
        print(f"::notice::fork pick: vi chi du coc {budget:.2f} FLOP -> miner re len truoc: "
              + ", ".join(f"{x[2].split()[1][8:]} {ESC[x[2].split()[0]]:.2f}" for x in order[:5] if x[2].split()[0] in ESC))
        got = order
    waiting = [e.split()[1][8:] for _, _, e in got[:TOP] if e.split()[0] in NO_OFFER]
    if waiting:
        print(f"::notice::fork pick: giu {len(waiting)} miner dat luat dang cho offer moi: " + ", ".join(waiting[:8]))
    snap_kept = [e.split()[1][8:] for _, _, e in got if e.split()[0] in SNAP_ONLY]
    if snap_kept:
        print("::notice::fork pick: FLOPScan loi o " + str(len(snap_kept)) + " miner -> giu nho bang top 20 + kiem truc tiep: " + ", ".join(snap_kept))
    for s, _, e in got: print(f"[fork pick] {s:.2f} {e.split()[1]}")
    if not got:
        print(f"::warning::fork pick: khong miner nao dat ca bac san (>= {fork_strict.MIN_RATE:.0%}/50 kenh, <= {fork_strict.MAX_BAD} het han/"
              f"{fork_strict.CLEAN} kenh, PAID trong {fork_strict.FRESH_SEC // 60} phut, ready) -- luot nay khong mo phien, 5 phut sau quet lai"); return
    print("::notice::fork pick: " + ", ".join(f"{e.split()[1][8:]} {s:.0%}" for s, _, e in got[:TOP]))
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write("miners=" + "; ".join(e for _, _, e in got[:TOP]) + "\n")
            # 20/12: loi o kiem truoc moi phien -- FLOPScan 503 lam fork_strict chan MOI miner ("khong doc duoc explorer")
            # du bo chon vua xac minh xong (cung luot). Cho cac miner nay qua khi FLOPScan loi; doc duoc thi van cham lai.
            f.write("fallback_ok=" + ",".join(e.split()[0] for _, _, e in got[:TOP] if e.split()[0] not in LONG_ONLY) + "\n")
            if offer_feed() and offer_feed() != "https://mailbox.testnet.flop.network": f.write("offer_feed=" + offer_feed() + "\n")
    # 19/12 chu vi "uu tien mo phien voi top 20": bao loi bot miner nao la uu tien (FLOP_DIRECT_PREFER_MINERS, core #42) --
    # chi cac miner top 20 DA QUA moi kiem tra o tren; bien repo FLOP_DIRECT_PREFER_MINERS (neu dat) van thang.
    top_ok = [e.split()[0] for _, _, e in got[:TOP] if e.split()[0] in pref and e.split()[0] not in LONG_ONLY]
    if top_ok and out:
        with open(out, "a", encoding="utf-8") as f: f.write("prefer=" + ",".join(top_ok) + "\n")
        print("::notice::fork pick: uu tien mo phien top 20: " + ", ".join(e.split()[1][8:] for _, _, e in got[:TOP] if e.split()[0] in pref))


if __name__ == "__main__":
    try: main()
    except Exception as e: print(f"::warning::fork pick loi {e!r}, giu danh sach co dinh")
    sys.exit(0)
