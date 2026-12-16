"""Fork: moi luot tu chon miner tot nhat tu fork_miner_pool.txt.

Diem = ti le PAID cua cac phien cua MOI vi voi miner do (mo 25-240 phut truoc, coc >= 3 FLOP; voucher = tien coc
phien PAID), co lam tron ve 70% khi it mau. Bo miner khong san sang (info-proof), khong co offer, hoac model khac
hash tren chain. Ghi `miners=` vao GITHUB_OUTPUT; loi bat ky -> khong ghi gi, workflow dung danh sach co dinh.
"""
import os, re, sys, time, secrets
from concurrent.futures import ThreadPoolExecutor
import requests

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


def big_adjust(s, rows, now):
    """Vi nay coc lon (toi 400). 15/12: 8 miner tra tot phien nho nhung hong phien >= 50 FLOP (vd miner3 4/14 lon vs
    190/296 tat ca). Du >= 4 phien lon da du tuoi -> diem = min(diem chung, diem phien lon); phien lon < 50% -> bo."""
    big = [c for c in rows if (now - c["openedAt"]) / 6e4 >= 25 and int(c["escrow"]) >= 50e18]
    if len(big) < 4: return s
    bp = sum(c["paymentStatus"] == "PAID" for c in big)
    b = (bp + 0.5 * 4) / (len(big) + 4)
    if bp / len(big) < 0.5: return None
    return min(s, b)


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
    rows = (get(f"{EXP}/compute-channels", miner=a, limit=100) or {}).get("data") or []
    if not rows: return None
    # Kenh moi nhat co cap 0 (miner khong the settle): >30% -> bo (giong kiem cua loi bot, nhung kiem TRUOC khi coc lon).
    cap0 = sum(int(c.get("capGflopsPerSec") or 0) == 0 for c in rows) / len(rows)
    if cap0 > 0.30: return None
    mh = rows[0].get("modelHash", "")
    now = time.time() * 1000
    # Miner dong: 100 kenh moi nhat co khi chi trong ~20 phut -> lat them trang (offset) toi khi du mau da dung tuoi.
    for off in (100, 200, 300):
        if sum((now - c["openedAt"]) / 6e4 >= 25 for c in rows) >= 15 or time.time() - T0 > BUDGET - 15: break
        more = (get(f"{EXP}/compute-channels", miner=a, limit=100, offset=off) or {}).get("data") or []
        if not more: break
        rows += more
    old = [c for c in rows if 25 <= (now - c["openedAt"]) / 6e4 <= 240 and int(c["escrow"]) >= 3e18]
    if len(old) < 5: return None                     # khong du mau -> khong doan (truoc day: mac dinh 70%)
    paid = sum(c["paymentStatus"] == "PAID" for c in old)
    s = (paid + 0.5 * 4) / (len(old) + 4)            # lam tron ve 50% voi 4 mau gia (LOCKED qua 25 phut = chua tra)
    s = big_adjust(s, rows, now)
    if s is None: return None
    if not re.fullmatch(r"0x[0-9a-f]{64}", mh): return None
    return s, len(old), f"{a} https://{host} {slug} {mh}"


def bad_for_us():
    """Miner co phien cua vi nay bi REFUNDED (het han) trong BAN_H gio qua -> tam bo (moi lan hong khoa coc ~35 phut)."""
    rows = (get(f"{EXP}/compute-channels", agent=WALLET, limit=40) or {}).get("data") or []
    now = time.time() * 1000
    return {c["miner"] for c in rows if c.get("paymentStatus") == "REFUNDED" and (now - c["openedAt"]) / 36e5 <= BAN_H}


def main():
    pool = [l for l in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fork_miner_pool.txt"), encoding="utf-8")
            if l.strip() and not l.startswith("#")]
    with ThreadPoolExecutor(24) as ex:
        got = [x for x in ex.map(score, pool) if x]
    got.sort(key=lambda x: -x[0])
    bad = bad_for_us()
    keep = [x for x in got if x[2].split()[0] not in bad]
    if len(keep) < len(got) and len(keep) >= 3:
        print("::notice::fork pick: tam bo " + ", ".join(x[2].split()[1][8:] for x in got if x not in keep) + f" (vua de phien cua vi het han, nghi {BAN_H:g}h)")
        got = keep
    # Chi giu miner tra >= 60%; it hon 3 thi ha xuong 50%; khong bao gio dua miner duoi 50% vao (14/12: luot 17:10Z
    # tung chon m61 30%, neuf-09 24% vi chi loc khi con du 3 miner tot).
    good = [x for x in got if x[0] >= 0.6]
    got = good if len(good) >= 3 else [x for x in got if x[0] >= 0.5]
    for s, n, e in got: print(f"[fork pick] {s:.2f} n{n} {e.split()[1]}")
    if len(got) < 3:
        print(f"::warning::fork pick: chi {len(got)} miner dat, giu danh sach co dinh"); return
    print("::notice::fork pick: " + ", ".join(f"{e.split()[1][8:]} {s:.0%}" for s, _, e in got[:TOP]))
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f: f.write("miners=" + "; ".join(e for _, _, e in got[:TOP]) + "\n")


if __name__ == "__main__":
    try: main()
    except Exception as e: print(f"::warning::fork pick loi {e!r}, giu danh sach co dinh")
    sys.exit(0)
