"""Fork 18/12 (chu vi): xep hang miner CHI DOC, chay moi 4 gio (workflow fork_rank_miners.yml), ghi nhom uu tien
fork_prefer_miners.json cho bo chon (fork_pick_miners.py). Khong ky, khong gui giao dich, khong ton FLOP.

Nguon: explorer chinh thuc testnet.flopscan.io (kenh compute cua tung miner, 24 gio qua). Ban dau dinh doc bang SilkNodes
(flop.silknodes.io/miners), nhung trang HTML khong chua bang -- bang tai sau qua /api/miners/rows, ma robots.txt cua
SilkNodes cam bot doc /api/ -> khong dung. Cac chi so tinh lai tu cung du lieu chain:
  - phien 24h, so agent khac nhau, Gn/gio (tong aggregateGn kenh PAID / 24), FLOP duoc tra (~85% coc kenh PAID).
Tieu chuan: chi miner da co trong fork_miner_pool.txt (co endpoint), model >= 14B, khong qwen3-32b,
  >= MIN_SESSIONS (1000) phien trong 24h, so agent khac nhau >= MIN_AGENT_RATIO (80%) so phien.
Nhom CONG SUAT CAO (chu vi 22/12): qwen3-14B, cap trung vi >= HICAP_MIN (9000), dat bac san cua fork_strict (>= 80% PAID
  trong 50 kenh hoan tat gan nhat...) -> dung TRUOC nhom duoi day, khong can du 1000 phien.
Dat -> xep theo Gn/gio, lay toi da TOP (20). Thieu -> bu tu fork_prefer_fallback.txt (khong ha tieu chuan).
Lich: tu bo qua neu lan thanh cong gan nhat < REFRESH_H (4) gio; loi -> giu danh sach cu, lan sau (30 phut) thu lai.
"""
import json
import os
import re
import sys
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = "https://testnet.flopscan.io/api"
POOL = os.path.join(HERE, "fork_miner_pool.txt")
FALLBACK = os.path.join(HERE, "fork_prefer_fallback.txt")
OUT = os.path.join(HERE, "fork_prefer_miners.json")
TOP = int(os.environ.get("FORK_RANK_TOP") or 20)
MIN_SESSIONS = int(os.environ.get("FORK_RANK_MIN_SESSIONS") or 1000)
MIN_AGENT_RATIO = float(os.environ.get("FORK_RANK_MIN_AGENT_RATIO") or 0.80)
MIN_MODEL_B = float(os.environ.get("FORK_MIN_MODEL_B") or 14)
REFRESH_H = float(os.environ.get("FORK_RANK_REFRESH_H") or 4)
PAGE = 100                                                     # 22/12: explorer chi tra toi da 100 kenh/trang (xin 200 -> sot nua so kenh)
MAX_PAGES = int(os.environ.get("FORK_RANK_MAX_PAGES") or 40)   # -> toi da 4000 kenh/miner
HICAP_MIN = int(os.environ.get("FORK_RANK_HICAP_MIN") or os.environ.get("FORK_MIN_CAP") or 9000)
HICAP_TOP = int(os.environ.get("FORK_RANK_HICAP_TOP") or 20)
MAX_ESCROW = float(os.environ.get("FORK_RANK_MAX_ESCROW") or 1.15)   # coc co dinh cua fork (chu vi 22/12)
MIN_CHEAP = 5                                                  # can >= 5 kenh PAID gan day coc <= MAX_ESCROW: miner chi nhan 2-20 FLOP thi bo
HICAP = []                                                     # rank() ghi nhom cong suat cao vao day
BUDGET = float(os.environ.get("FORK_RANK_BUDGET_SEC") or 1500)
DAY_MS = 24 * 3600 * 1000
T0 = time.time()


def model_size(slug):
    m = re.search(r"(\d+(?:\.\d+)?)b\b", (slug or "").lower())
    return float(m.group(1)) if m else 0.0


def read_pool(path=None):
    """[(addr, host)] tu fork_miner_pool.txt (dong: <SS58> <host>)."""
    out = []
    for line in open(path or POOL, encoding="utf-8"):
        p = line.split()
        if len(p) >= 2 and not line.startswith("#"):
            out.append((p[0], p[1].replace("https://", "").strip("/")))
    return out


def probe_model(host):
    """Ten model miner tu bao (info-proof, chi doc); loi -> ''."""
    import secrets
    try:
        p = requests.post(f"https://{host}/session/info-proof", json={"challenge": secrets.token_hex(32)}, timeout=12).json()
        return ((p.get("model_identity") or {}).get("registry_model") or "").lower()
    except (requests.RequestException, ValueError, AttributeError):
        return ""


def pool_candidates(path=None, probe=probe_model):
    """[(addr, host, slug)]: miner co endpoint trong pool, model >= 14B, khong qwen3-32b."""
    from concurrent.futures import ThreadPoolExecutor
    pool = read_pool(path)
    with ThreadPoolExecutor(24) as ex:
        slugs = list(ex.map(lambda x: probe(x[1]), pool))
    return [(a, h, s) for (a, h), s in zip(pool, slugs)
            if s and "qwen3-32b" not in s and model_size(s) >= MIN_MODEL_B]


def _get(path, **q):
    for _ in range(4):
        if time.time() - T0 > BUDGET:
            return None
        try:
            r = requests.get(f"{EXP}/{path}", params=q, headers={"User-Agent": "technocore-fork-rank"}, timeout=40)
            if r.ok and "Era-T" not in r.text:
                return r.json()
        except (requests.RequestException, ValueError):
            pass
        time.sleep(3)
    return None


def fetch_24h(miner, now_ms, get=_get):
    """Kenh 24h qua cua miner, hoac None neu doc khong du (explorer loi / het ngan sach)."""
    rows = []
    for page in range(MAX_PAGES):
        j = get("compute-channels", miner=miner, limit=PAGE, offset=page * PAGE)
        if j is None:
            return None
        d = j.get("data") or []
        rows += d
        if not d or int(d[-1].get("openedAt") or 0) < now_ms - DAY_MS:
            break
    return [r for r in rows if int(r.get("openedAt") or 0) >= now_ms - DAY_MS]


def stats(rows):
    paid = [r for r in rows if str(r.get("paymentStatus")).upper() == "PAID"]
    n = len(rows)
    agents = len({r.get("agent") for r in rows})
    return {
        "sessions24h": n,
        "agents24h": agents,
        "agentRatio": round(agents / n, 3) if n else 0.0,
        "paid24h": len(paid),
        "gnPerHour": round(sum(int(r.get("aggregateGn") or 0) for r in paid) / 24),
        "paidFlop24h": round(sum(int(r.get("escrow") or 0) for r in paid) / 1e18 * 0.85, 2),
    }


def qualifies(s):
    return s["sessions24h"] >= MIN_SESSIONS and s["agentRatio"] >= MIN_AGENT_RATIO


def hicap_entry(rows, now_ms):
    """{cap, paidRate50} neu miner 14B cong suat cao va dat bac san PAID; khong -> None."""
    import fork_strict
    if not rows or fork_strict.size_reason(rows):
        return None
    caps = sorted(int(r.get("capGflopsPerSec") or 0) for r in rows[:20] if int(r.get("capGflopsPerSec") or 0) > 0)
    cap = caps[len(caps) // 2] if caps else 0
    if cap < HICAP_MIN:
        return None
    cheap = sum(str(r.get("paymentStatus")).upper() == "PAID" and int(r.get("escrow") or 0) <= (MAX_ESCROW + 0.01) * 1e18 for r in rows[:300])
    if cheap < MIN_CHEAP:
        return None
    rate, _ = fork_strict.judge(rows, now_ms)
    return None if rate is None else {"cap": cap, "paidRate50": round(rate, 2)}


def rank(cands, now_ms, get=_get):
    """(top, read_ok): top = [{address, host, ...stats}] dat chuan, xep Gn/gio giam dan, toi da TOP.
    read_ok False neu qua nua so miner khong doc duoc (explorer loi) -> nguoi goi giu danh sach cu."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(int(os.environ.get("FORK_RANK_WORKERS") or 8)) as ex:
        all_rows = list(ex.map(lambda c: fetch_24h(c[0], now_ms, get=get), cands))
    ok, good, failed = 0, [], 0
    HICAP.clear()
    for (a, host, slug), rows in zip(cands, all_rows):
        if rows is None:
            failed += 1
            continue
        ok += 1
        s = stats(rows)
        h = hicap_entry(rows, now_ms)
        if h:
            HICAP.append(dict(address=a, host=host, model=slug, source="explorer", group="hicap", **h, **s))
        if qualifies(s):
            good.append(dict(address=a, host=host, model=slug, source="explorer", **s))
    HICAP.sort(key=lambda x: (x["paidRate50"] < 0.90, -x["cap"]))      # >= 90% PAID truoc, roi cap giam dan
    del HICAP[HICAP_TOP:]
    good.sort(key=lambda x: -x["gnPerHour"])
    return good[:TOP], (ok > 0 and failed <= len(cands) // 2)


def load_fallback(path=None):
    try:
        return [l.split()[0] for l in open(path or FALLBACK, encoding="utf-8") if l.strip() and not l.startswith("#")]
    except OSError:
        return []


def pad(top, fallback, cands):
    """Bu cho du TOP tu danh sach du phong (chi miner con trong pool, khong trung)."""
    have = {x["address"] for x in top}
    hosts = {a: h for a, h, *_ in cands}
    out = list(top)
    for a in fallback:
        if len(out) >= TOP:
            break
        if a in have or a not in hosts:
            continue
        out.append({"address": a, "host": hosts[a], "source": "fallback"})
        have.add(a)
    return out


def load_state(path=None):
    try:
        return json.load(open(path or OUT, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def due(state, now_s):
    return now_s - float(state.get("lastOk") or 0) >= REFRESH_H * 3600 - 120


def main():
    now_s = time.time()
    state = load_state()
    if not due(state, now_s) and os.environ.get("FORK_RANK_FORCE") != "1":
        print(f"::notice::fork rank: danh sach con moi ({(now_s - float(state.get('lastOk') or 0)) / 3600:.1f}h) -> giu")
        return 0
    cands = pool_candidates()
    top, read_ok = rank(cands, now_s * 1000)
    if not read_ok:
        state["lastFail"] = now_s
        if not state.get("miners"):
            state["miners"] = pad([], load_fallback(), cands)
        json.dump(state, open(OUT, "w", encoding="utf-8"), indent=1)
        print(f"::warning::fork rank: explorer loi -> giu danh sach cu ({len(state['miners'])} miner), thu lai sau 30 phut")
        return 0
    n_good = len(top)
    hi = {x["address"] for x in HICAP}
    miners = list(HICAP) + [m for m in pad(top, load_fallback(), cands) if m["address"] not in hi]
    state = {"lastOk": now_s, "updated": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(now_s)),
             "criteria": {"minSessions24h": MIN_SESSIONS, "minAgentRatio": MIN_AGENT_RATIO, "minModelB": MIN_MODEL_B,
                          "top": TOP}, "qualified": n_good, "highCap": len(HICAP), "miners": miners}
    json.dump(state, open(OUT, "w", encoding="utf-8"), indent=1)
    print(f"::notice::fork rank: {len(HICAP)} miner cong suat cao (cap >= {HICAP_MIN}), {n_good} miner dong phien / {len(cands)} ung vien: "
          + ", ".join(m["host"].split(".")[0] for m in miners))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:   # khong bao gio lam hong workflow: giu file cu
        print(f"::warning::fork rank loi {e!r} -> giu danh sach cu")
        sys.exit(0)
