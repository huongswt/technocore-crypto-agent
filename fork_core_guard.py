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


def single_balance(bal, mult, reserve, top, keep=Decimal(5), tip=Decimal(0)):
    """28/12 13:21: vi 7.92, offer_balance phong 2 kenh coc 0.45 nen bao du 0.89 -> moi offer 1 FLOP bi tu choi, du mo DUNG MOT
    kenh thi vi van con 5.60. Tra so du de mo mot kenh coc toi `top`; None = cach thuong da du (hoac khong du ca mot kenh).
    Chi dung khi luot bi ep con 1 phien (xem wrap)."""
    if reserve >= 1000 or mult <= 0:
        return None
    one = min(top, bal - keep - OPEN_PER_MULT * mult - tip)
    core = reserve + CORE_OPEN_PER_MULT * mult
    out = min(bal, core + one)
    return None if one < LOW or out <= offer_balance(bal, mult, reserve, keep, tip) else out


ONE = {"FLOP_DIRECT_MAX_PER_RUN": "1", "FLOP_DIRECT_PARALLEL": "1"}


def from_offer():
    return (os.environ.get("FLOP_DIRECT_ESCROW_FROM_OFFER") or "").strip().lower() in ("1", "on", "true", "yes")


def _nums(fee_fn, per_mult):
    e = os.environ.get
    return (Decimal(str(fee_fn())) / per_mult(), Decimal(e("FLOP_DIRECT_FEE_RESERVE") or "0"), Decimal(e("FORK_KEEP_FLOP") or "5"),
            Decimal(e("FLOP_DIRECT_MAX_FLOP") or "1.5"))


def single_start(fn, fee_fn, per_mult):
    """So du that neu luot nay nen mo dung 1 kenh; None = chay nhu cu (ke ca khi doc loi)."""
    try:
        if fee_fn is None or not from_offer():
            return None
        real = Decimal(str(fn(WALLET)))
        mult, reserve, keep, top = _nums(fee_fn, per_mult)
        return real if single_balance(real, mult, reserve, top, keep, open_tip()) is not None else None
    except Exception:
        return None


def long_room(fn, fee_fn, per_mult):
    """30/12: coc cao nhat cho MOT kenh dai ma sau phi mo + tip vi van >= keep; "0" khi khong doc duoc hoac luot dang GIU."""
    try:
        mult, reserve, keep, _ = _nums(fee_fn, per_mult)
        if reserve >= 1000 or not from_offer():
            return "0"
        return str(max(Decimal(0), Decimal(str(fn(WALLET))) - keep - OPEN_PER_MULT * mult - open_tip()))
    except Exception:
        return "0"


def ready_guard(ready, fn, start):
    """Che do 1 kenh: lenh mo hong van mat phi (~1.3 FLOP) -> vi da tut thi khong thu miner nua trong luot."""
    def check(m):
        try:
            if Decimal(str(fn(WALLET))) < start - Decimal("0.3"):
                return "vi vua tra phi mo, giu >= 5 FLOP"
        except Exception:
            pass
        return ready(m)
    return check


def long_note():
    """28/12: gia tri THAT cua cac bien quyet dinh kenh dai (bien repo co the de len mac dinh trong yml)."""
    e = os.environ.get
    return f"tran coc {e('FLOP_DIRECT_MAX_FLOP') or '-'}/{e('FLOP_DIRECT_ESCROW_CAP') or '-'}, luot " + " / ".join(f"{k} {e('FLOP_DIRECT_' + v) or '-'}" for k, v in (
        ("co ban", "TURNS"), ("nhanh", "FAST_TURNS"), ("han luot", "RUN_BUDGET_SEC"), ("cho", "TIMEOUT_SEC"),
        ("khoa", "MAX_DURATION_SEC")))


def balance_guard(fn, fee_fn, per_mult, single=False):
    def balance(addr):
        b = fn(addr)
        try:
            if b is None or fee_fn is None:
                return b
            real = Decimal(str(b))
            mult, reserve, keep, top = _nums(fee_fn, per_mult)
            if from_offer():
                one = single_balance(real, mult, reserve, top, keep, open_tip()) if single or os.environ.get("FORK_ONE") else None
                out = offer_balance(real, mult, reserve, keep, open_tip()) if one is None else one
            else:
                out = cap_balance(real, mult, reserve, top, keep, open_tip())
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
        fn, start, old = kw.get("balance_fn"), None, {}
        if fn:
            start = single_start(fn, kw.get("fee_fn"), per_mult)
            kw["balance_fn"] = balance_guard(fn, kw.get("fee_fn"), per_mult, start is not None)
        if kw.get("fetch_channel") and kw.get("network") == "testnet":
            kw["fetch_channel"] = fetch_guard(kw["fetch_channel"])
        if fn and os.environ.get("FORK_ESCROW_LONG"):
            os.environ["FORK_LONG_ROOM"] = long_room(fn, kw.get("fee_fn"), per_mult)
        if start is not None:
            print(f"::notice title=fork mot kenh::vi {start:.2f} FLOP chi du 1 kenh -> luot nay mo toi da 1, vi van >= 5")
            if kw.get("ready_fn"):
                kw["ready_fn"] = ready_guard(kw["ready_fn"], fn, start)
            old = {k: os.environ.get(k) for k in ONE}
            os.environ.update(ONE)
        try:
            return orig(state, *a, **kw)
        finally:
            for k, v in old.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    return run_step
