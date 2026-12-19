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

import fork_strict

EXP = "https://testnet.flopscan.io/api"
MB = "https://mailbox.testnet.flop.network/api/session-offers"
TOP, BUDGET = int(os.environ.get("FORK_PICK_TOP", "7")), 110
WALLET = os.environ.get("FORK_WALLET", "5HqzMyiCkY1yxFB7RBe2xDZrGhdZF3ZZk3RunxGqPnNXzVva")
BAN_H = float(os.environ.get("FORK_BAN_HOURS", "6"))   # miner de phien CUA VI NAY het han -> nghi BAN_H gio
EXCLUDE_MODELS = [x.strip().lower() for x in (os.environ.get("FORK_EXCLUDE_MODELS") or "qwen3-32b").split(",") if x.strip()]
T0 = time.time()


def get(url, **q):
    for _ in range(3):
        if time.time() - T0 > BUDGET: return None
        try:
            r = requests.get(url, params=q, timeout=15)
            if r.ok: return r.json()
        except (requests.RequestException, ValueError): pass
        time.sleep(1)
    return None


def score(line):
    a, host = line.split()[:2]
    try:
        p = requests.post(f"https://{host}/session/info-proof", json={"challenge": secrets.token_hex(32)}, timeout=12).json()
        slug = ((p.get("model_identity") or {}).get("registry_model") or "").lower()
        if not p.get("ready") or not slug: return None
        if any(x in slug for x in EXCLUDE_MODELS): return None   # chu vi 16/12: bo het miner qwen3-32B
    except (requests.RequestException, ValueError): return None
    offers = (get(MB, miner=a, limit=20) or {}).get("data") or []
    if not offers: return None
    # 17/12 chu vi: coc 1 FLOP -> bo miner ma moi offer deu doi coc toi thieu > coc cua ta (phien se bi tu choi).
    try:
        mins = [int((o.get("offer") or {}).get("minEscrow") or 0) / 1e18 for o in offers]
        if mins and min(mins) > float(os.environ.get("FLOP_DIRECT_MAX_FLOP") or 1) + 1e-9: return None
    except (TypeError, ValueError):
        pass
    rows = fork_strict.fetch(a, get=get, budget_end=T0 + BUDGET - 10) or []
    if not rows: return None
    # Kenh moi nhat co cap 0 (miner khong the settle): >30% -> bo (giong kiem cua loi bot, nhung kiem TRUOC khi coc lon).
    cap0 = sum(int(c.get("capGflopsPerSec") or 0) == 0 for c in rows[:100]) / len(rows[:100])
    # 18/12 "lam theo vi top": vi dung dau rai kenh tren miner flopmesh co ~50% kenh cap 0 (khong settle, coc hoan sau
    # timeout, mat phi). Noi 30% -> 40%: 18/12 15:30 loi bot tu bo miner co ~42% kenh cap 0 ("114/200 ... cap 0, thu
    # miner khac") -> chon miner tren muc do chi phi lan trong luot; giu khop voi loi.
    if cap0 > float(os.environ.get("FORK_CAP0_MAX") or "0.40"): return None
    mh = rows[0].get("modelHash", "")
    rate, why = fork_strict.judge(rows, time.time() * 1000)
    if rate is None:
        print(f"[fork pick] bo {host}: {why}"); return None
    if not re.fullmatch(r"0x[0-9a-f]{64}", mh): return None
    if fork_strict.top_tier(rows, time.time() * 1000):
        TOP_TIER.add(a)
    return rate, last_paid(rows), f"{a} https://{host} {slug} {mh}"


TOP_TIER = set()   # 19/12: miner dat bac chat (>= 85%, 0 het han / 10 kenh, PAID trong 60 phut)


def last_paid(rows):
    """Gio PAID moi nhat (ms) -- de xep cac miner cung ti le."""
    return max((int(c.get("updatedAt") or c.get("openedAt") or 0) for c in rows if c.get("paymentStatus") == "PAID"), default=0)


def bad_for_us():
    """Miner co phien cua vi nay bi REFUNDED (het han) trong BAN_H gio qua -> tam bo (moi lan hong khoa coc ~35 phut)."""
    rows = (get(f"{EXP}/compute-channels", agent=WALLET, limit=40) or {}).get("data") or []
    now = time.time() * 1000
    return {c["miner"] for c in rows if c.get("paymentStatus") == "REFUNDED" and (now - c["openedAt"]) / 36e5 <= BAN_H}


MIN_MODEL_B = float(os.environ.get("FORK_MIN_MODEL_B") or 14)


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


def main():
    pool = [l for l in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fork_miner_pool.txt"), encoding="utf-8")
            if l.strip() and not l.startswith("#")]
    with ThreadPoolExecutor(24) as ex:
        got = [x for x in ex.map(score, pool) if x]
    # 17/12: voucher = aggregateGn x 2e-8, Gn ~ 2 x so tham so model x token -> cung coc 2 FLOP, miner 14B cho ~3.5x
    # voucher so voi 4B. Moi miner trong `got` da dat luat chat (>= 90% PAID) -> uu tien model LON truoc, roi ti le PAID.
    # 18/12 chu vi: nhom uu tien tu fork_rank_miners.py (moi 4 gio, >= 1000 phien/24h, >= 80% agent khac nhau, xep Gn/gio).
    # Chi doi THU TU: moi miner van phai qua het kiem tra (luat PAID, cap 0, offer, ready, model) nhu cu.
    pref = preferred()
    got.sort(key=lambda x: (-model_size(x[2]), pref.get(x[2].split()[0], 999), -x[0], -x[1]))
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
        print("::notice::fork pick: tam bo " + ", ".join(x[2].split()[1][8:] for x in got if x not in keep) + f" (vua de phien cua vi het han, nghi {BAN_H:g}h)")
        got = keep
    # 19/12 chu vi: chi dung bac chat neu co; khong co -> ha xuong bac san (>= 80%, <= 1 het han, PAID trong 120 phut).
    top = [x for x in got if x[2].split()[0] in TOP_TIER]
    if top:
        print(f"::notice::fork pick: {len(top)} miner dat bac chat (>= {fork_strict.TOP_RATE:.0%}, 0 het han/{fork_strict.CLEAN} kenh, PAID trong {fork_strict.TOP_FRESH_SEC // 60} phut)")
        got = top
    elif got:
        print(f"::notice::fork pick: khong miner nao dat bac chat -> ha xuong bac san (>= {fork_strict.MIN_RATE:.0%}, <= {fork_strict.MAX_BAD} het han/{fork_strict.CLEAN} kenh, PAID trong {fork_strict.FRESH_SEC // 60} phut)")
    for s, _, e in got: print(f"[fork pick] {s:.2f} {e.split()[1]}")
    if not got:
        print(f"::warning::fork pick: khong miner nao dat ca bac san (>= {fork_strict.MIN_RATE:.0%}/50 kenh, <= {fork_strict.MAX_BAD} het han/"
              f"{fork_strict.CLEAN} kenh, PAID trong {fork_strict.FRESH_SEC // 60} phut, ready) -- luot nay khong mo phien, 5 phut sau quet lai"); return
    print("::notice::fork pick: " + ", ".join(f"{e.split()[1][8:]} {s:.0%}" for s, _, e in got[:TOP]))
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f: f.write("miners=" + "; ".join(e for _, _, e in got[:TOP]) + "\n")
    # 19/12 chu vi "uu tien mo phien voi top 20": bao loi bot miner nao la uu tien (FLOP_DIRECT_PREFER_MINERS, core #42) --
    # chi cac miner top 20 DA QUA moi kiem tra o tren; bien repo FLOP_DIRECT_PREFER_MINERS (neu dat) van thang.
    top_ok = [e.split()[0] for _, _, e in got[:TOP] if e.split()[0] in pref]
    if top_ok and out:
        with open(out, "a", encoding="utf-8") as f: f.write("prefer=" + ",".join(top_ok) + "\n")
        print("::notice::fork pick: uu tien mo phien top 20: " + ", ".join(e.split()[1][8:] for _, _, e in got[:TOP] if e.split()[0] in pref))


if __name__ == "__main__":
    try: main()
    except Exception as e: print(f"::warning::fork pick loi {e!r}, giu danh sach co dinh")
    sys.exit(0)
