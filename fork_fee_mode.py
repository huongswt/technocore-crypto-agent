"""Fork 13/12 toi (chu vi chot lai): MOI phien mo qua SDK, vi ban va cua loi private (cho miner tra loi 180 s thay 60 s)
chi co tac dung tren duong SDK. FORK_CLI_FEE_LIMIT (mac dinh 0 = luon SDK) dat lai 50 thi quay ve: <= 50x dung CLI.

Doc TransactionPayment.NextFeeMultiplier qua RPC (chi doc storage, khong ton phi). Ghi FLOP_DIRECT_MAX_FEE_MULT vao GITHUB_ENV (buoc chay bot khong dat bien nay nen nhan gia tri o day):
  - he so <= CLI_LIMIT (50)  -> trong: FLOP_DIRECT_MAX_FEE_MULT de trong, bot mo phien bang CLI nhu truoc.
  - he so >  CLI_LIMIT       -> <SDK_CAP> (bien repo FLOP_DIRECT_MAX_FEE_MULT, trong thi 100): mo qua SDK.
  - doc loi / script loi     -> <SDK_CAP> (giu nhu cu, khong mat luot).
"""
import os, sys
from decimal import ROUND_UP, Decimal
import requests

KEY = "0x3f1467a096bcd71a5b6a0c8155e208103f2edf3bdf381debe331ab7446addfdc"
RPCS = [u for u in [os.environ.get("FLOP_DIRECT_RPC_URL", "").strip()] if u.startswith("http")] + [
    "https://testnet.flop.network/", "https://flop-testnet-rpc.publicnode.com/"]
CLI_LIMIT = Decimal(os.environ.get("FORK_CLI_FEE_LIMIT") or "0")
SDK_CAP = (os.environ.get("FORK_SDK_FEE_MULT") or "").strip() or "100"
HARD_CAP = int(os.environ.get("FORK_SDK_FEE_HARD_CAP") or "200")


def read_mult():
    for u in RPCS:
        try:
            r = requests.post(u, json={"jsonrpc": "2.0", "id": 1, "method": "state_getStorage", "params": [KEY]}, timeout=15)
            raw = r.json()["result"]
            m = Decimal(int.from_bytes(bytes.fromhex(raw[2:])[:16], "little")) / Decimal(10) ** 18
            if m.is_finite() and m > 0: return m
        except Exception:
            continue
    return None


def write(val):
    for k in ("GITHUB_ENV", "GITHUB_OUTPUT"):
        out = os.environ.get(k)
        if out:
            with open(out, "a", encoding="utf-8") as f:
                f.write(f"FLOP_DIRECT_MAX_FEE_MULT={val}\n" if k == "GITHUB_ENV" else f"mult={val}\n")


KEEP = Decimal(os.environ.get("FORK_KEEP_FLOP") or "5")
OPEN_PER_MULT, REFUND_PER_MULT = Decimal("0.011"), Decimal("0.015")   # do 04/12 (flop_direct.py)
CORE_OPEN_PER_MULT = Decimal("0.0099")   # phi mo loi private tu chua (do 22/12)


def escrow():
    try:
        # 19/12: tran phi (20x/100x chu vi chot) tinh theo coc goc 1 FLOP, khong theo tran coc 1.5 cho miner antju
        return Decimal(os.environ.get("FORK_FEE_BASE_ESCROW") or "1")
    except Exception:
        return Decimal(2)


WALLET = os.environ.get("FORK_WALLET") or "5HqzMyiCkY1yxFB7RBe2xDZrGhdZF3ZZk3RunxGqPnNXzVva"
RICH_FLOP = Decimal(os.environ.get("FORK_RICH_FLOP") or "6.9")


def read_balance():
    """So du kha dung (free - frozen) qua RPC HTTPS; loi -> None."""
    import hashlib
    try:
        import flop_gateway
        pk = flop_gateway.account_pubkey(WALLET)
    except Exception:
        return None
    if pk is None:
        return None
    key = ("0x26aa394eea5630e07c48ae0c9558cef7b99d880ec681799c0cf30e8886371da9"
           + hashlib.blake2b(pk, digest_size=16).hexdigest() + pk.hex())
    for u in RPCS:
        try:
            r = requests.post(u, json={"jsonrpc": "2.0", "id": 1, "method": "state_getStorage", "params": [key]}, timeout=15)
            b = bytes.fromhex(str(r.json()["result"] or "")[2:])
            if len(b) >= 64:
                free, frozen = int.from_bytes(b[16:32], "little"), int.from_bytes(b[48:64], "little")
                return Decimal(max(0, free - frozen)) / Decimal(10) ** 18
        except Exception:
            continue
    return None


_BAL = []


def fee_pct():
    """18/12 chu vi "nang tran phi de toi uu voucher": vi > RICH_FLOP (50) -> phi mo <= FORK_FEE_PCT_RICH (55% coc 1 FLOP
    ~ 50x); vi it hon / khong doc duoc so du -> FORK_FEE_PCT (22% ~ 20x) de vi khong can vi phi."""
    low = Decimal(os.environ.get("FORK_FEE_PCT") or "0.10")
    rich = os.environ.get("FORK_FEE_PCT_RICH")
    if not rich:
        return low
    if not _BAL:
        _BAL.append(read_balance())
    b = _BAL[0]
    return max(low, Decimal(rich)) if (b is not None and b > RICH_FLOP) else low


def fee_cap_mult():
    """He so phi toi da de phi mo kenh <= FORK_FEE_PCT (10%) tien coc. Coc lon (>= 100) -> khong gioi han o day."""
    e = escrow()
    if e >= 100:
        return None
    return fee_pct() * e / OPEN_PER_MULT


BREAK_N = int(os.environ.get("FORK_BREAK_N") or "4")            # so kenh hong lien tiep de ngat
BREAK_WINDOW_H = float(os.environ.get("FORK_BREAK_WINDOW_H") or "3")
BREAK_PAUSE_MIN = float(os.environ.get("FORK_BREAK_PAUSE_MIN") or "60")
STUCK_MIN = 25   # kenh LOCKED qua 25 phut ma chua PAID -> coi la hong (kenh tot settle trong ~20 phut)


def breaker(rows, now_ms):
    """18/12 17:30: 8 kenh 1 FLOP lien tiep hong luc mang nghen (phi 100x, miner bao 'hang cho vLLM qua han', settle
    khong kip) -> mat ~18 FLOP, 0 voucher. Cau dao: BREAK_N kenh gan nhat (trong BREAK_WINDOW_H gio) deu hong va
    khong kenh nao PAID -> tam dung mo kenh toi BREAK_PAUSE_MIN phut sau kenh moi nhat. Tra ve ly do hoac ''."""
    rows = sorted((r for r in rows or [] if isinstance(r, dict) and r.get("openedAt")), key=lambda r: -int(r["openedAt"]))
    recent = [r for r in rows if now_ms - int(r["openedAt"]) <= BREAK_WINDOW_H * 3600e3]
    if any(str(r.get("paymentStatus")).upper() == "PAID" for r in recent):
        return ""
    def bad(r):
        st = str(r.get("paymentStatus")).upper()
        return st == "REFUNDED" or (st == "LOCKED" and now_ms - int(r["openedAt"]) > STUCK_MIN * 60e3)
    last = recent[:BREAK_N]
    if len(last) < BREAK_N or not all(bad(r) for r in last):
        return ""
    until = int(last[0]["openedAt"]) + BREAK_PAUSE_MIN * 60e3
    if now_ms >= until:
        return ""
    return f"{BREAK_N} kenh gan nhat deu hong, 0 kenh PAID trong {BREAK_WINDOW_H:g}h -> tam dung mo kenh {round((until - now_ms) / 60e3)} phut"


def breaker_check():
    """Doc kenh cua vi tren explorer; loi -> khong ngat (giu hanh vi cu)."""
    import time as _t
    try:
        r = requests.get("https://testnet.flopscan.io/api/compute-channels", params={"agent": WALLET, "limit": 12},
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        rows = r.json().get("data") or []
    except Exception:
        return ""
    return breaker(rows, _t.time() * 1000)


def hold_sessions():
    out = os.environ.get("GITHUB_ENV")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write("FORK_FEE_RESERVE=1000000\n")


def reserve(m):
    """15/12 chu vi chot: coc mot phien = so du - 5 FLOP giu lai - phi mo kenh - phi lay lai coc phong khi loi.
    22/12 chu vi "cho mo toi 7,5": bo khoan chua phi lay lai (phi hoan 1.39 FLOP o 100x > coc 1.15, khong dung toi). Loi bot
    TU tru them phi mo ~0.0099 x he so (dong "da chua 1000000.99") -> o day chi chua phan bien: tong = 5 + phi mo x1.25.
    O 100x: chua 5.39, mo duoc khi vi >= ~6.88 (coc 0.5) / ~7.53 (coc 1.15), sau khi mo con >= 5. Doc loi -> tinh theo 100x."""
    m = m if m is not None else Decimal(100)
    return (KEEP + (OPEN_PER_MULT * Decimal("1.25") - CORE_OPEN_PER_MULT) * m).quantize(Decimal("0.01"), rounding=ROUND_UP)


def write_reserve(m):
    r = reserve(m)
    out = os.environ.get("GITHUB_ENV")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"FORK_FEE_RESERVE={r}\n")
    hs = ('%.0fx' % m) if m is not None else 'khong ro'
    print(f"::notice::fork coc: chua {r} FLOP (giu {KEEP} + bien phi mo o he so {hs}; loi tu chua phi mo); coc theo muc miner doi (0.5-1.5 FLOP; phien tu 28 luot toi 4), chu vi 30/12")


def main():
    m = read_mult()
    try:
        fc = fee_cap_mult()      # phi co the len toi tran trong luc mo -> chua phan bien theo tran, vi van >= 5
        write_reserve(max(m, fc) if m is not None and fc is not None else m)
    except Exception as e:
        print(f"::warning::fork coc: loi {e!r} -> giu muc chua mac dinh")
    if m is None:
        val, why = SDK_CAP, f"khong doc duoc he so phi -> giu tran SDK {SDK_CAP}x"
    elif m > CLI_LIMIT:
        val = SDK_CAP
        # 14/12 toi: he so len ~99x > tran 95x -> 174 FLOP nam yen ca gio. Tran tu nang theo he so (+15%, toi da
        # HARD_CAP); chi phi van bi chan boi tran phi = 10% tien coc (ban va "tran phi theo coc").
        try:
            if m * Decimal("1.05") > Decimal(SDK_CAP):
                val = str(min(HARD_CAP, int(m * Decimal("1.15")) + 1))
        except Exception:
            val = SDK_CAP
        # 17/12 14:16: coc 2 FLOP, he so 55x -> phi mo ~0.58 FLOP = 29% coc (luat: phi <= 10% coc). Tran he so phi
        # = 10% coc / phi mo moi 1x; he so cao hon -> SDK tu choi mo, bot cho phi giam (khong dot FLOP vao phi).
        fee_cap = fee_cap_mult()
        # 24/12 21:50: doc duoc 85x -> tran 95x, luc mo phi da len 100x -> "exceeds ceiling 95x", mat luot da bat duoc offer.
        # He so nhay 85-100x trong vai phut -> tran = dung muc chu vi chot (100x vi du / 20x vi it), khong theo so vua doc.
        if fee_cap is not None:
            val = str(max(1, int(fee_cap)))
        why = f"he so phi {m:.1f}x -> mo qua SDK (tran {val}x, cho miner 180 s)"
        if fee_cap is not None and m > fee_cap:
            why = f"he so phi {m:.1f}x > {fee_cap:.0f}x (phi mo > {fee_pct() * 100:.0f}% coc {escrow()} FLOP) -> GIU, cho phi giam"
            # 17/12 21:41: tran SDK 9x khong du -- loi roi xuong CLI va van mo phien o 40x (mat ~1 FLOP phi). Chan
            # cung: dat phan chua rat lon -> loi thay khong du so du kha dung -> luot nay khong mo phien nao.
            hold_sessions()
    else:
        val, why = "", f"he so phi {m:.1f}x <= {CLI_LIMIT}x -> mo bang CLI"
    try:
        brk = breaker_check()
    except Exception:
        brk = ""
    if brk:
        why += f"; CAU DAO: {brk}"
        hold_sessions()
    print(f"::notice::fork fee mode: {why}")
    write(val)


if __name__ == "__main__":
    try: main()
    except Exception as e:
        print(f"::warning::fork fee mode loi {e!r} -> giu tran SDK {SDK_CAP}x")
        write(SDK_CAP)
    sys.exit(0)
