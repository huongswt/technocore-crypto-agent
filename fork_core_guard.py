"""Fork 23/12: boc flop_direct.run_step, chi doi hai ham dau vao (loi rieng khong can biet).

1) balance_fn: hai phien song song chi tru COC vao so du kha dung, khong tru phi mo cua phien thu hai -> 23/12 19:52 vi con
   4.54 (< 5 chu vi chot). Bao so du vua du cho dung so phien ma sau khi tra ca coc lan phi vi van >= FORK_KEEP_FLOP.
2) fetch_channel: explorer tra 503 o tung kenh (danh sach cua vi van doc duoc) -> kenh da PAID van bi dem "cho explorer ghi
   nhan", du 20 la loi ngung mo kenh. Doc kenh loi thi lay dong cua kenh do trong danh sach; khong co thi bao loi nhu cu."""
import os
import time
from decimal import ROUND_FLOOR, Decimal

WALLET = os.environ.get("FORK_WALLET") or "5HqzMyiCkY1yxFB7RBe2xDZrGhdZF3ZZk3RunxGqPnNXzVva"
LIST_URL = "https://testnet.flopscan.io/api/compute-channels"
OPEN_PER_MULT, CORE_OPEN_PER_MULT = Decimal("0.0117"), Decimal("0.0099")   # phi mo that (do 23/12: 1.167 o 100x) / loi tu chua
SLACK = Decimal("0.1")


def open_tip():
    """Tip moi lenh mo kenh (chu vi 24/12: 0.15), khong hoan lai -> tinh vao phi mo."""
    t = Decimal(os.environ.get("FLOP_DIRECT_OPEN_TIP") or "0")
    return min(max(t, Decimal(0)), Decimal("0.5"))


def cap_balance(bal, mult, reserve, escrow, keep=Decimal(5), tip=Decimal(0)):
    """So du bao cho loi: khong bao gio cao hon so that. Vi du 100x, coc 1.15, chua 5.39: 9.18 -> du 1 phien thay vi 2."""
    if reserve >= 1000 or escrow <= 0 or mult <= 0:      # 1000000 = luot GIU: de nguyen
        return bal
    n = int(((bal - keep) / (escrow + OPEN_PER_MULT * mult + tip)).to_integral_value(rounding=ROUND_FLOOR))
    if n < 1:
        return bal                                       # duoi mot phien: loi tu chan bang phan chua nhu cu
    return min(bal, reserve + CORE_OPEN_PER_MULT * mult + escrow * n + min(tip * n, escrow - Decimal("0.15")) + SLACK)   # phan tip < 1 coc: loi khong mo them kenh


LOW = Decimal("0.45")          # coc nho nhat co the gap khi coc theo offer (san 0.5 dat trong fork_patch.py)


def offer_balance(bal, mult, reserve, keep=Decimal(5), tip=Decimal(0)):
    """Coc theo offer: loi chi dem TONG coc <= X, khong biet se mo may kenh va khong tru phi mo cua kenh sau. Chon X lon nhat
    ma du chia thanh nhieu kenh coc LOW nhat co the thi sau moi phi mo + tip vi van >= keep."""
    if reserve >= 1000 or mult <= 0:
        return bal
    budget, cost, best = bal - keep, OPEN_PER_MULT * mult + tip, Decimal(0)
    for k in range(1, 200):
        x = min(budget - k * cost, LOW * (k + 1) - Decimal("0.01"))      # X < LOW x (k+1) -> khong the mo qua k kenh
        if x >= LOW * k:
            best = max(best, x)
        elif budget < k * cost:
            break
    return bal if best <= 0 else min(bal, reserve + CORE_OPEN_PER_MULT * mult + best)


def long_note():
    """28/12: gia tri THAT cua cac bien quyet dinh kenh dai (bien repo co the de len mac dinh trong yml)."""
    e = os.environ.get
    return f"tran coc {e('FLOP_DIRECT_MAX_FLOP') or '-'}/{e('FLOP_DIRECT_ESCROW_CAP') or '-'}, luot " + " / ".join(f"{k} {e('FLOP_DIRECT_' + v) or '-'}" for k, v in (
        ("co ban", "TURNS"), ("nhanh", "FAST_TURNS"), ("han luot", "RUN_BUDGET_SEC"), ("cho", "TIMEOUT_SEC"),
        ("khoa", "MAX_DURATION_SEC")))


def balance_guard(fn, fee_fn, per_mult):
    def balance(addr):
        b = fn(addr)
        try:
            if b is None or fee_fn is None:
                return b
            real = Decimal(str(b))
            mult = Decimal(str(fee_fn())) / per_mult()
            reserve = Decimal(os.environ.get("FLOP_DIRECT_FEE_RESERVE") or "0")
            keep = Decimal(os.environ.get("FORK_KEEP_FLOP") or "5")
            if (os.environ.get("FLOP_DIRECT_ESCROW_FROM_OFFER") or "").strip().lower() in ("1", "on", "true", "yes"):
                out = offer_balance(real, mult, reserve, keep, open_tip())
            else:
                out = cap_balance(real, mult, reserve, Decimal(os.environ.get("FLOP_DIRECT_MAX_FLOP") or "1.15"), keep, open_tip())
        except Exception:
            return b
        if out < real:
            print(f"::notice title=fork so du::vi {real:.2f} FLOP -> bao loi {out:.2f} de sau khi mo kenh vi van >= 5; {long_note()}")
            return float(out)
        return b
    return balance


def list_rows(get=None, sleep=time.sleep):
    if get is None:
        import requests
        get = requests.get
    for i in range(3):
        try:
            r = get(LIST_URL, params={"agent": WALLET, "limit": 100}, headers={"User-Agent": "flop-agent/1.0"}, timeout=15)
            rows = r.json().get("data") if r.status_code == 200 else None
            if isinstance(rows, list):
                return {str(x.get("channelId") or "").lower(): x for x in rows if isinstance(x, dict)}
        except Exception:
            pass
        if i < 2:
            sleep(3)
    return {}


def fetch_guard(fn, rows_fn=list_rows):
    cache = {}

    def fetch(cid):
        try:
            return fn(cid)
        except Exception:
            if "rows" not in cache:                      # doc danh sach MOT lan moi luot
                cache["rows"] = rows_fn()
                print(f"::notice title=fork kenh::explorer loi o tung kenh -> dung danh sach cua vi ({len(cache['rows'])} kenh)")
            row = cache["rows"].get(str(cid).lower())
            if row is None:
                raise
            return row
    return fetch


def wrap(orig, per_mult):
    def run_step(state, *a, **kw):
        if kw.get("balance_fn"):
            kw["balance_fn"] = balance_guard(kw["balance_fn"], kw.get("fee_fn"), per_mult)
        if kw.get("fetch_channel") and kw.get("network") == "testnet":
            kw["fetch_channel"] = fetch_guard(kw["fetch_channel"])
        return orig(state, *a, **kw)
    return run_step
