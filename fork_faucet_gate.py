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


def hold_until(now, grants, spent, mult=MULT, cap=None, floor=FLOOR, wait_max=None):
    """grants: [(ts_giay, FLOP)] cac lan faucet cap. spent: FLOP da chi tu lan cap gan nhat.
    Tra None neu nen xin ngay, nguoc lai thoi diem (giay) nen xin lai.

    15/12: tran 1000/24h moi la gioi han that. Giu den khi du cho tron khoan gap doi chi co loi neu
    cho ngan; cho lau (vd 22 gio) thi cho trong cua tran bi bo phi. Mo phong 5 ngay: giu tuyet doi
    ~730 FLOP/ngay, xin phan con trong khi phai cho > 6 gio ~900-1000 FLOP/ngay.
    -> Du cho trong <= WAIT_MAX (6 gio) thi cho; lau hon thi xin ngay phan con trong (>= 10)."""
    cap = CAP if cap is None else cap
    wait_max = WAIT_MAX if wait_max is None else wait_max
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


def _get(path, params):
    import requests
    for _ in range(6):
        try:
            r = requests.get(EXPLORER + path, params=params, timeout=25)
            if r.status_code == 200:
                return r.json()
        except Exception:
            pass
        time.sleep(5)
    return None


def read_state(now):
    """(grants 24h+, da chi tu lan cap gan nhat) doc tu explorer; None neu khong doc duoc."""
    import flop_agent_claim as fac
    txs, off = [], 0
    while off <= 300:
        j = _get(f"accounts/{WALLET}/transactions", {"limit": 50, "offset": off})
        rows = j if isinstance(j, list) else (j or {}).get("data")
        if not isinstance(rows, list):
            return None
        txs += rows
        ts = [int(t.get("timestamp") or 0) // 1000 for t in rows if isinstance(t, dict)]
        if len(rows) < 50 or (ts and min(ts) < now - DAY):
            break
        off += 50
    else:
        return None      # chua doc het 24 gio giao dich -> khong biet du han muc -> GIU
    grants = [(g["ts"], g["amount"]) for g in fac.incoming_grants(txs, WALLET) if g["amount"] >= 1]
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


def spent_after(rows, last):
    """Lop 3 (than trong): tinh ca phien dang cho (chua PAID) vao so da chi -> du kien lon hon -> cho lau hon,
    khong bao gio xin som. Chi bo phien da hoan/huy."""
    return sum(int(x.get("escrow") or 0) / 1e18 for x in rows if isinstance(x, dict)
               and int(x.get("openedAt") or 0) // 1000 >= last
               and not any(b in str(x.get("paymentStatus") or "").upper() for b in BAD))


def refresh_cap(get=None):
    """17/12: faucet ha tran 24h tu 1000 xuong 100 FLOP. Doc tran that tu /limits moi luot; loi -> giu gia tri cu."""
    global CAP
    try:
        if get is None:
            import requests
            get = requests.get
        r = get("https://faucet.flop.network/limits", timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        v = float(r.json()["agent"]["rolling24HourCapFlop"])
        if v > 0:
            CAP = v
    except Exception:
        pass
    return CAP


def main():
    now = time.time()
    refresh_cap()
    st = read_state(now)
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
    print(f"::notice::fork faucet gate: da nhan {used:.0f}/{CAP:.0f} trong 24h, con {CAP - used:.0f} < du kien "
          f"{want:.0f} -> GIU, xin luc {when} (gio VN)")
    hold()


def claim_check(now):
    """Kiem lai NGAY LUC XIN (14/12 20:16: cong chay dau luot thay 'chua chi' -> cho xin; trong luot bot mo phien 173.72
    FLOP roi moi xin -> faucet chi con cho 88, mat ~259 FLOP phan gap doi). Tra (ok, ly do, giu_toi|None)."""
    refresh_cap()
    st = read_state(now)
    if st is None:
        return False, "khong doc duoc explorer -> GIU", now + 300
    grants, spent = st
    used = sum(a for t, a in grants if now - t < DAY)
    want = min(CAP, max(FLOOR, spent * MULT))
    h = hold_until(now, grants, spent, cap=CAP)
    if h is None:
        return True, f"da nhan {used:.0f}/{CAP:.0f}, du kien {want:.0f}, se nhan ~{min(want, CAP - used):.0f} -> xin", None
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
