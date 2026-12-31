"""Fork 17/12 (chu vi chot): luat chon miner TRUOC MOI PHIEN, tinh tren kenh cua miner voi MOI agent (toan mang).

Chi dung mot miner khi DU ca 4 dieu kien:
  1. >= 90% trong 50 kenh HOAN TAT gan nhat (PAID hoac REFUNDED) da PAID (chua du 50 kenh hoan tat -> khong dung);
  2. 10 kenh hoan tat gan nhat khong co kenh nao het thoi gian cho (REFUNDED / timedout);
  3. co kenh PAID (settle) trong 60 phut qua;
  4. dang san sang (info-proof ready) -- bo chon kiem bang info-proof, loi bot kiem lai ngay truoc khi mo phien.
Xep hang theo ti le (1). Dung o fork_pick_miners.py (moi luot) va trong blocked() cua flop_direct.py (fork_patch,
"kiem miner truoc moi phien"). Khong doc duoc explorer -> KHONG dung miner (khong doan).
"""
import json
import os
import time

import requests

EXP = "https://testnet.flopscan.io/api"
WINDOW = 50
# 19/12 chu vi (luat moi, thay luat 50% cua 18/12): hai bac.
#  - Bac SAN (dung ca o kiem truoc moi phien trong loi bot): >= 80% PAID / 50 kenh hoan tat, <= 1 het han trong 10 kenh
#    hoan tat gan nhat, co PAID trong 120 phut.
#  - Bac CHAT (bo chon uu tien): >= 85% PAID, 0 het han trong 10 kenh gan nhat, co PAID trong 60 phut.
#  Bo chon chi ha xuong bac san khi khong miner nao dat bac chat; khong ai dat bac san -> khong mo phien (khong mo bua).
MIN_RATE = float(os.environ.get("FORK_STRICT_MIN_RATE") or "0.80")
CLEAN = int(os.environ.get("FORK_STRICT_CLEAN") or "10")
MAX_BAD = int(os.environ.get("FORK_STRICT_MAX_BAD") or "1")
FRESH_SEC = int(float(os.environ.get("FORK_STRICT_FRESH_MIN") or "120") * 60)
TOP_RATE = float(os.environ.get("FORK_STRICT_TOP_RATE") or "0.85")
TOP_MAX_BAD = int(os.environ.get("FORK_STRICT_TOP_MAX_BAD") or "0")
TOP_FRESH_SEC = int(float(os.environ.get("FORK_STRICT_TOP_FRESH_MIN") or "60") * 60)
MAX_PAGES, CACHE_SEC = 6, 60
_cache = {}


def _completed(r):
    return str(r.get("paymentStatus") or "").upper() in ("PAID", "REFUNDED") or r.get("status") == "timedout"


def _paid(r):
    return str(r.get("paymentStatus") or "").upper() == "PAID"


def _ms(r, k):
    try:
        return int(r.get(k) or 0)
    except (TypeError, ValueError):
        return 0


# 26/12: kenh da qua han ma chua ai hoan coc van la LOCKED, truoc day khong duoc dem -> miner 5CXqB68v nhin nhu 89% PAID nhung
# that chi ~50% (22/49 kenh treo), vi ket 2 kenh o do. Kenh LOCKED cu hon thoi gian PAID lau nhat cua chinh miner + 5 phut
# (kep trong 35-75 phut) = het han, tinh nhu REFUNDED.
LATE_MIN, LATE_MAX = 35 * 60_000, 75 * 60_000
# 31/12: do 29.445 kenh da xong: kenh coc <= 12 FLOP con khoa o phut 75 van duoc tra 51-68%, o phut 120 chi con 9-21% (phien dai chay
# ~90-115 phut); coc lon hon thi phut 75 chi con 7-21%. Moc 75 cho moi co dem nham phien dang chay la hong. Thu lui 13 gio: so luot
# miner dat luat +41%, ti le tra cua phien mo sau do 75% (cu 76%).
LATE_SMALL_MAX, SMALL_ESCROW = 120 * 60_000, 12 * 10 ** 18


def _late_cap(r):
    e = _ms(r, "escrow")                         # khong co so coc -> moc cu
    return LATE_SMALL_MAX if 0 < e <= SMALL_ESCROW else LATE_MAX


def expire_overdue(rows, now_ms):
    """Ban sao `rows`, trong do kenh LOCKED qua han duoc danh dau status = "timedout" (khong sua danh sach goc;
    kenh dang chot "settling" khong tinh)."""
    took = [_ms(r, "updatedAt") - _ms(r, "openedAt") for r in rows if _paid(r)]
    longest = max(LATE_MIN, max(took, default=LATE_SMALL_MAX) + 5 * 60_000)
    return [dict(r, status="timedout") if str(r.get("paymentStatus") or "").upper() == "LOCKED" and r.get("status") == "open"
            and _ms(r, "openedAt") and now_ms - _ms(r, "openedAt") > min(_late_cap(r), longest) else r for r in rows]


def judge(rows, now_ms, min_rate=None, max_bad=None, fresh_sec=None):
    """(ti le PAID tren 50 kenh hoan tat gan nhat, '') neu dat ca dieu kien 1-3, nguoc lai (None, ly do).
    Mac dinh = bac san; truyen min_rate/max_bad/fresh_sec de cham bac chat."""
    MIN_RATE_ = MIN_RATE if min_rate is None else min_rate
    MAX_BAD_ = MAX_BAD if max_bad is None else max_bad
    FRESH_ = FRESH_SEC if fresh_sec is None else fresh_sec
    rows = expire_overdue([r for r in rows or [] if isinstance(r, dict)], now_ms)
    done = sorted((r for r in rows if _completed(r)), key=lambda r: -_ms(r, "openedAt"))
    if len(done) < WINDOW:
        return None, f"moi co {len(done)}/{WINDOW} kenh hoan tat"
    last = done[:WINDOW]
    rate = sum(_paid(r) for r in last) / WINDOW
    if rate < MIN_RATE_:
        return None, f"PAID {rate:.0%} < {MIN_RATE_:.0%} trong {WINDOW} kenh hoan tat gan nhat"
    bad = sum(not _paid(r) for r in last[:CLEAN])
    if bad > MAX_BAD_:
        return None, f"{bad} kenh het han trong {CLEAN} kenh hoan tat gan nhat (toi da {MAX_BAD_})"
    if not any(_paid(r) and now_ms - (_ms(r, "updatedAt") or _ms(r, "openedAt")) <= FRESH_ * 1000 for r in rows):
        return None, f"khong co kenh PAID trong {FRESH_ // 60} phut qua"
    return rate, ""


def top_tier(rows, now_ms):
    """True neu miner dat bac CHAT (>= 85%, 0 het han / 10 kenh, PAID trong 60 phut)."""
    return judge(rows, now_ms, TOP_RATE, TOP_MAX_BAD, TOP_FRESH_SEC)[0] is not None


def fetch(miner, get=None, budget_end=None):
    """Kenh explorer cua miner, lat trang toi khi du WINDOW kenh hoan tat (toi da MAX_PAGES trang); loi -> None."""
    get = get or _get
    rows = []
    for page in range(MAX_PAGES):
        if budget_end is not None and time.time() > budget_end:
            break
        data = get(f"{EXP}/compute-channels", miner=miner, limit=100, offset=page * 100)
        if data is None:
            return None if not rows else rows
        got = (data.get("data") if isinstance(data, dict) else data) or []
        rows += got
        if len(got) < 100 or sum(_completed(r) for r in rows if isinstance(r, dict)) >= WINDOW:
            break
    return rows


def _get(url, **q):
    """Doc tung miner (nhe): 5 lan x 10 s, cach 3 s (21/12: FLOPScan thuong tra loi o lan 2-8; 3 lan x 1 s lam bo het miner
    tot "khong doc duoc explorer"). Kiem suc khoe FLOPScan dung get_retry() (12 lan) -- xem explorer_up()."""
    for _ in range(int(os.environ.get("FORK_MINER_READ_TRIES") or 5)):
        try:
            r = requests.get(url, params=q, timeout=TRY_TIMEOUT)
            if r.ok:
                j = r.json()
                if valid(j):
                    return j
        except (requests.RequestException, ValueError):
            pass
        time.sleep(float(os.environ.get("FORK_MINER_READ_GAP") or 3))
    return None


# 19/12 chu vi: truoc moi lan mo kenh, doc FLOPScan moi lan timeout 10 s, toi da 12 lan, cach nhau 5 s (lan dau = lan 1).
# Chi dung cho DOC du lieu miner -- khong bao gio retry giao dich mo kenh / thanh toan.
TRIES = int(os.environ.get("FORK_EXP_TRIES") or 12)
TRY_TIMEOUT = float(os.environ.get("FORK_EXP_TIMEOUT") or 10)
TRY_GAP = float(os.environ.get("FORK_EXP_GAP") or 5)
STATS = {"tries": 0, "waited": 0.0, "ok": None, "errors": []}


def valid(j):
    """Du lieu FLOPScan hop le: dict co danh sach 'data'."""
    return isinstance(j, dict) and isinstance(j.get("data"), list)


def get_retry(url, tries=None, timeout=None, gap=None, sleep=time.sleep, req=None, log=print, **q):
    """GET FLOPScan voi retry; ghi STATS (so lan, giay cho, loi tung lan). Thanh cong + hop le -> json, het lan -> None."""
    tries, timeout, gap = tries or TRIES, timeout or TRY_TIMEOUT, TRY_GAP if gap is None else gap
    req = req or requests.get
    for i in range(1, tries + 1):
        STATS["tries"] = i
        t0 = time.time()
        try:
            r = req(url, params=q, timeout=timeout)
            if not r.ok:
                err = f"HTTP {r.status_code}"
            else:
                j = r.json()
                if valid(j):
                    STATS["ok"] = True
                    if i > 1:
                        log(f"::notice::fork explorer: doc duoc o lan {i}/{tries} (cho {STATS['waited']:.0f} s)")
                    return j
                err = "du lieu khong hop le"
        except requests.Timeout:
            err = f"timeout {timeout:g} s"
        except (requests.RequestException, ValueError) as e:
            err = type(e).__name__
        STATS["errors"].append(err)
        STATS["waited"] += time.time() - t0
        log(f"fork explorer: lan {i}/{tries} loi ({err})")
        if i < tries:
            sleep(gap)
            STATS["waited"] += gap
    STATS["ok"] = False
    log(f"::warning::fork explorer: FLOPScan loi ca {tries} lan (cho {STATS['waited']:.0f} s) -> dung nguon du phong")
    return None


_UP = {}


def explorer_up(**kw):
    """Kiem FLOPScan mot lan moi tien trinh (12 lan retry); True/False."""
    if "v" not in _UP:
        _UP["v"] = get_retry(f"{EXP}/compute-channels", limit=1, **kw) is not None
    return _UP["v"]


def fallback_ok():
    """Miner bo chon da xac minh qua nguon du phong (FORK_STRICT_FALLBACK_OK, dia chi cach nhau dau phay)."""
    return {x.strip() for x in (os.environ.get("FORK_STRICT_FALLBACK_OK") or "").split(",") if x.strip()}


# 28/12 chu vi "Ha xuong 70%": rieng nhom fork_long_group.txt, va CHI khi mo phien nhieu luot (>= 12 luot); phien 8 luot va miner
# ngoai nhom van can 80%. Luat het han / PAID gan day / cap giu nguyen. Sau 10 kenh cua vi o nhom nay ma < 50% PAID -> tu ve 80%.
GROUP_RATE = float(os.environ.get("FORK_GROUP_MIN_RATE") or 0.70)
GROUP_SINCE_MS = 1_798_426_800_000     # 28/12/2026 03:00Z: chi dem kenh mo tu luc bat luat nay
GROUP_TRIAL, GROUP_KEEP = 10, 0.5


def group_ok(rows, group, now_ms):
    """False khi vi da co >= GROUP_TRIAL kenh xong o nhom (tu GROUP_SINCE_MS) ma duoi GROUP_KEEP da PAID."""
    mine = [r for r in rows or [] if r.get("miner") in group and _ms(r, "openedAt") >= GROUP_SINCE_MS]
    done = [r for r in expire_overdue(mine, now_ms) if _completed(r)]
    return len(done) < GROUP_TRIAL or sum(map(_paid, done)) / len(done) >= GROUP_KEEP


LONG_SINCE_MS = 1798440313948     # luc bat phien > 16 luot


def long_ok(rows, group, now_ms):
    """False (ve 16 luot) khi tu LONG_SINCE_MS nhom co >= 2 kenh cua vi khong duoc tra va chung chiem tu mot nua."""
    mine = [r for r in rows or [] if r.get("miner") in group and _ms(r, "openedAt") >= LONG_SINCE_MS]
    done = [r for r in expire_overdue(mine, now_ms) if _completed(r)]
    bad = len(done) - sum(map(_paid, done))
    return bad < 2 or bad * 2 < len(done)


def long_allowed():
    own_bad_channels()                                   # nap _chan["long_ok"]
    return _chan["long_ok"]


def floor_rate(miner, turns=None):
    """Muc PAID toi thieu cua miner cho phien `turns` luot (mac dinh: FLOP_DIRECT_TURNS dang dat)."""
    import fork_long_group as lg
    try:
        turns = int(os.environ.get("FORK_CORE_LONG") or os.environ.get("FLOP_DIRECT_TURNS") or 0) if turns is None else turns
    except ValueError:
        turns = 0
    if turns < lg.MIN_TURNS or GROUP_RATE >= MIN_RATE or miner not in lg.members():
        return MIN_RATE
    own_bad_channels()                                   # nap _chan["group_ok"] (cache CACHE_SEC giay)
    return GROUP_RATE if _chan["group_ok"] else MIN_RATE


def reason(miner, get=None, turns=None):
    """'' neu miner dat dieu kien 1-3 ngay luc nay (so lieu moi, cache CACHE_SEC giay), nguoc lai ly do bo."""
    now = time.time()
    floor = floor_rate(miner, turns)
    ck = miner if floor == MIN_RATE else (miner, floor)
    hit = _cache.get(ck)
    if hit and now - hit[0] <= CACHE_SEC:
        return hit[1]
    rows = fetch(miner, get=get)
    if rows is None and miner in fallback_ok():
        why = ""   # FLOPScan loi; bo chon da xac minh miner qua nguon du phong (lich su settle top 20 + kiem truc tiep)
    else:
        why = "khong doc duoc explorer" if rows is None else judge(rows, now * 1000, floor)[1]
        if not why and rows:
            why = size_reason(rows)
    if not why:
        why = own_open_fails().get(miner, "")
    if not why and (miner in own_bad_channels() or miner in failed_for_us([r for r in rows or [] if r.get("agent") == WALLET], now * 1000)):
        why = f"vua lam hong kenh cua vi nay (nghi {BAN_H:g} gio, lap lai thi {REPEAT_BAN_H:g} gio)"
    _cache[ck] = (now, why)
    return why


# 25/12: 21:59-23:28 bot mo 5 lan vao CUNG miner 5HbcKhSi, 4 lenh hong tren chain ("miner capacity full"), moi lenh mat ~1.32
# FLOP phi + tip (5.3 FLOP). Loi rieng chi nghi miner do ~15 phut, ma vong cho offer lai dua dung no len dau. Lenh hong khong
# tao kenh nen failed_for_us (doc compute-channels) khong thay -> doc giao dich cua vi. Khong doc duoc -> dung so da luu.
# 25/12 07:55: FLOPScan loi dung luc chon -> so trong, bot mo lan nua vao miner dang nghi, mat them 1.32 FLOP -> luu cac lenh
# hong ra tep (cache GitHub giu qua cac luot); so moi doc duoc thi gop vao.
WALLET = os.environ.get("FORK_WALLET") or "5HqzMyiCkY1yxFB7RBe2xDZrGhdZF3ZZk3RunxGqPnNXzVva"
OPEN_FAIL_H = (2, 6, 24)     # so gio nghi sau 1 / 2 / >= 3 lenh mo hong trong 24 gio, tinh tu lenh hong gan nhat
_own = {"at": 0.0, "v": {}}
FAILS_FILE = os.environ.get("FORK_OPEN_FAILS_FILE") or "fork_open_fails.json"


def _saved_fails():
    """[[miner, ms], ...] cac lenh mo hong da luu; tep thieu / hong -> []."""
    try:
        with open(FAILS_FILE, encoding="utf-8") as f:
            return [[str(m), float(t)] for m, t in json.load(f)]
    except (OSError, ValueError, TypeError):
        return []


def _merge_fails(txs, now_ms):
    """Gop lenh hong trong `txs` voi so da luu (24 gio gan nhat), ghi lai tep; tra ve danh sach giao dich hong."""
    seen = {(m, t) for m, t in _saved_fails()}
    for t in txs or []:
        try:
            if t["section"] == "computeChannel" and str(t["method"]).startswith("openChannel") and t["success"] is False:
                seen.add((str(t["params"][0]["miner"]), float(t["timestamp"])))
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    keep = sorted(x for x in seen if now_ms - x[1] <= 24 * 36e5)
    if txs is not None:
        try:
            with open(FAILS_FILE, "w", encoding="utf-8") as f:
                json.dump(keep, f)
        except OSError:
            pass
    return [{"section": "computeChannel", "method": "openChannel", "success": False, "timestamp": t, "params": [{"miner": m}]}
            for m, t in keep]


def open_fails(txs, now_ms):
    """{miner: ly do} cac miner dang phai nghi vi lenh mo kenh cua vi nay toi ho vua hong tren chain."""
    bad = {}
    for t in txs or []:
        try:
            if t["section"] != "computeChannel" or not str(t["method"]).startswith("openChannel") or t["success"] is not False:
                continue
            age = (now_ms - float(t["timestamp"])) / 36e5
            if age <= 24:
                bad.setdefault(t["params"][0]["miner"], []).append(age)
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    out = {}
    for m, ages in bad.items():
        rest = OPEN_FAIL_H[min(len(ages), len(OPEN_FAIL_H)) - 1]
        if min(ages) < rest:
            out[m] = f"{len(ages)} lenh mo cua vi hong tren chain trong 24 gio (nghi {rest} gio)"
    return out


def own_open_fails(req=None, now=None):
    """open_fails() tu 50 giao dich gan nhat cua vi; cache CACHE_SEC giay, FLOPScan loi -> dung so da luu."""
    now = time.time() if now is None else now
    if _own["at"] and now - _own["at"] <= CACHE_SEC:
        return _own["v"]
    for i in range(4):
        try:
            r = (req or requests.get)(f"{EXP}/accounts/{WALLET}/transactions", params={"limit": 50}, timeout=TRY_TIMEOUT)
            j = r.json() if r.ok else None
            rows = j.get("data") if isinstance(j, dict) else j
            if isinstance(rows, list):
                _own["v"] = open_fails(_merge_fails(rows, now * 1000), now * 1000)
                break
        except (requests.RequestException, ValueError):
            pass
        if req is None and i < 3:
            time.sleep(2)
    else:
        _own["v"] = {**_own["v"], **open_fails(_merge_fails(None, now * 1000), now * 1000)}
    _own["at"] = now
    return _own["v"]


# --- miner vua lam hong KENH cua vi nay ---
# 26/12: luat nghi 6 / 24 gio truoc chi nam o buoc chon danh sach (fork_pick_miners); duong cho offer khong qua buoc do -> 07:25
# mo lai vao 5CXqB68v trong khi kenh 05:15 con treo. Gio kiem ca o reason(), ngay truoc khi mo.
BAN_H = float(os.environ.get("FORK_BAN_HOURS", "6"))   # miner de phien CUA VI NAY het han -> nghi BAN_H gio
STUCK_MIN = float(os.environ.get("FORK_STUCK_MIN") or 60)        # LOCKED qua 60 phut (han kenh ~31 phut) = hong
REPEAT_BAN_H = float(os.environ.get("FORK_REPEAT_BAN_HOURS") or 24)   # >= 2 kenh hong trong 72 gio -> nghi 24 gio


def failed_for_us(rows, now_ms):
    """Miner vua lam hong kenh cua vi nay. 23/12: bot hoan lay lai coc khi phi cao nen kenh hong nam o LOCKED/open chu
    khong thanh REFUNDED -> truoc day khong bi tinh (5EA9HpfB hong 3 kenh van duoc chon). Kenh dang chay (tre hon
    STUCK_MIN) va kenh dang chot (settling) khong tinh. 1 lan -> nghi BAN_H gio; >= 2 lan / 72 gio -> REPEAT_BAN_H."""
    ages = {}
    for c in rows:
        try:
            age = (now_ms - float(c["openedAt"])) / 36e5
            stuck = c.get("paymentStatus") == "LOCKED" and c.get("status") == "open" and age * 60 > STUCK_MIN
            if c.get("paymentStatus") == "REFUNDED" or stuck: ages.setdefault(c["miner"], []).append(age)
        except (KeyError, TypeError, ValueError):
            continue
    return {m for m, a in ages.items() if min(a) <= BAN_H or (min(a) <= REPEAT_BAN_H and sum(x <= 72 for x in a) >= 2)}


_chan = {"at": 0.0, "v": set(), "group_ok": True, "long_ok": True}


def own_bad_channels(req=None, now=None):
    """failed_for_us() tu 100 kenh gan nhat cua vi; cache CACHE_SEC giay, FLOPScan loi -> dung ket qua truoc."""
    now = time.time() if now is None else now
    if _chan["at"] and now - _chan["at"] <= CACHE_SEC:
        return _chan["v"]
    for i in range(4):
        try:
            r = (req or requests.get)(f"{EXP}/compute-channels", params={"agent": WALLET, "limit": 100}, timeout=TRY_TIMEOUT)
            j = r.json() if r.ok else None
            if valid(j):
                _chan["v"] = failed_for_us(j["data"], now * 1000)
                import fork_long_group as lg
                _chan["group_ok"] = group_ok(j["data"], set(lg.members()), now * 1000)
                _chan["long_ok"] = long_ok(j["data"], set(lg.turn_members()), now * 1000)
                break
        except (requests.RequestException, ValueError):
            pass
        if req is None and i < 3:
            time.sleep(2)
    _chan["at"] = now
    return _chan["v"]


MODEL_14B = "0x4f8fcb1427199f8eaeaab751b6df123366a5792d021a695223c2c78e9e2634ce"
MIN_CAP = int(os.environ.get("FORK_MIN_CAP") or 9000)   # 21/12 23:50: 6000 -> 9000: cap ~7k chi 1.4-2.6M G_n/kenh, cap >=12k ~7M, cung phi mo

PACE = {}   # 28/12: toc do THAT (G_n/khoi) cua cac kenh PAID dai; fork_long_group dung de tinh so luot


def pace_of(rows):
    """Trung vi G_n / so khoi mo->chot cua kenh PAID >= 8M G_n; < 3 kenh -> 0. Cap ghi tren chain qua lac quan: latent-financial
    cap 18k nhung 33M G_n mat ~5700 khoi (~6k/khoi); boarders cap 40k chay ~25k/khoi."""
    v = []
    for r in rows or []:
        try:
            gn, n = int(r["aggregateGn"]), int(r["statusBlockNumber"]) - int(r["openedBlock"])
        except (KeyError, TypeError, ValueError):
            continue
        if r.get("paymentStatus") == "PAID" and gn >= 8_000_000 and n > 0:
            v.append(gn / n)
    return sorted(v)[(len(v) - 1) // 2] if len(v) >= 3 else 0


def size_reason(rows):
    """21/12 chu vi: chi giu qwen3-14B; bo miner cap thap. Do 20/12: miner cap ~2.5-5k chi chay 1 luot/kenh (het thoi
    gian phien) -> ~1.3M G_n; cap >= 14k chay du luot -> 5-7M. Cung phi mo ~1.1 FLOP -> miner cap thap kem 4-5 lan.
    Lay tu cac kenh gan day cua miner (moi agent): model cua kenh moi nhat + cap trung vi (bo kenh cap 0)."""
    mh = str(rows[0].get("modelHash") or "")
    import fork_big
    if fork_big.ours(rows[0].get("miner"), mh):          # 31/12 chu vi "cho coc 20": chi hai miner deepseek nay duoc khac model
        return ""
    if mh and mh != MODEL_14B:
        return f"model khong phai qwen3-14B ({mh[:10]}...)"
    caps = sorted(int(r.get("capGflopsPerSec") or 0) for r in rows[:20] if int(r.get("capGflopsPerSec") or 0) > 0)
    cap = caps[len(caps) // 2] if caps else 0
    if rows[0].get("miner"):
        PACE[rows[0]["miner"]] = min(cap, pace_of(rows))
    if caps and cap < MIN_CAP:
        return f"cap trung vi {cap} < {MIN_CAP} (chi kip 1 luot/kenh, it G_n)"
    return ""
