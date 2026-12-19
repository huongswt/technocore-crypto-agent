"""Fork 17/12 (chu vi chot): luat chon miner TRUOC MOI PHIEN, tinh tren kenh cua miner voi MOI agent (toan mang).

Chi dung mot miner khi DU ca 4 dieu kien:
  1. >= 90% trong 50 kenh HOAN TAT gan nhat (PAID hoac REFUNDED) da PAID (chua du 50 kenh hoan tat -> khong dung);
  2. 10 kenh hoan tat gan nhat khong co kenh nao het thoi gian cho (REFUNDED / timedout);
  3. co kenh PAID (settle) trong 60 phut qua;
  4. dang san sang (info-proof ready) -- bo chon kiem bang info-proof, loi bot kiem lai ngay truoc khi mo phien.
Xep hang theo ti le (1). Dung o fork_pick_miners.py (moi luot) va trong blocked() cua flop_direct.py (fork_patch,
"kiem miner truoc moi phien"). Khong doc duoc explorer -> KHONG dung miner (khong doan).
"""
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


def judge(rows, now_ms, min_rate=None, max_bad=None, fresh_sec=None):
    """(ti le PAID tren 50 kenh hoan tat gan nhat, '') neu dat ca dieu kien 1-3, nguoc lai (None, ly do).
    Mac dinh = bac san; truyen min_rate/max_bad/fresh_sec de cham bac chat."""
    MIN_RATE_ = MIN_RATE if min_rate is None else min_rate
    MAX_BAD_ = MAX_BAD if max_bad is None else max_bad
    FRESH_ = FRESH_SEC if fresh_sec is None else fresh_sec
    rows = [r for r in rows or [] if isinstance(r, dict)]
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
    for _ in range(3):
        try:
            r = requests.get(url, params=q, timeout=15)
            if r.ok:
                return r.json()
        except (requests.RequestException, ValueError):
            pass
        time.sleep(1)
    return None


def reason(miner, get=None):
    """'' neu miner dat dieu kien 1-3 ngay luc nay (so lieu moi, cache CACHE_SEC giay), nguoc lai ly do bo."""
    now = time.time()
    hit = _cache.get(miner)
    if hit and now - hit[0] <= CACHE_SEC:
        return hit[1]
    rows = fetch(miner, get=get)
    why = "khong doc duoc explorer" if rows is None else judge(rows, now * 1000)[1]
    _cache[miner] = (now, why)
    return why
