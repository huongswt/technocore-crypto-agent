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
WINDOW, FRESH_SEC = 50, 3600
# 18/12 chu vi "lam theo vi top": vi dung dau (5EMZ6uk4) rai 17 kenh/ngay tren 16 miner 14B, chap nhan ~50% kenh hong
# (coc hoan lai, chi mat phi). Noi luat: >= 50% PAID, toi da 3 kenh hong trong 5 kenh hoan tat gan nhat.
MIN_RATE = float(os.environ.get("FORK_STRICT_MIN_RATE") or "0.50")
CLEAN = int(os.environ.get("FORK_STRICT_CLEAN") or "5")
MAX_BAD = int(os.environ.get("FORK_STRICT_MAX_BAD") or "3")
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


def judge(rows, now_ms):
    """(ti le PAID tren 50 kenh hoan tat gan nhat, '') neu dat ca dieu kien 1-3, nguoc lai (None, ly do)."""
    rows = [r for r in rows or [] if isinstance(r, dict)]
    done = sorted((r for r in rows if _completed(r)), key=lambda r: -_ms(r, "openedAt"))
    if len(done) < WINDOW:
        return None, f"moi co {len(done)}/{WINDOW} kenh hoan tat"
    last = done[:WINDOW]
    rate = sum(_paid(r) for r in last) / WINDOW
    if rate < MIN_RATE:
        return None, f"PAID {rate:.0%} < {MIN_RATE:.0%} trong {WINDOW} kenh hoan tat gan nhat"
    bad = sum(not _paid(r) for r in last[:CLEAN])
    if bad > MAX_BAD:
        return None, f"{bad} kenh het han trong {CLEAN} kenh hoan tat gan nhat (toi da {MAX_BAD})"
    if not any(_paid(r) and now_ms - (_ms(r, "updatedAt") or _ms(r, "openedAt")) <= FRESH_SEC * 1000 for r in rows):
        return None, f"khong co kenh PAID trong {FRESH_SEC // 60} phut qua"
    return rate, ""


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
