"""Fork 31/12 (chu vi: "Cho coc 20"): phien coc 20 FLOP, toi 140 luot, CHI voi hai miner deepseek-v4.1-flash cua RBS Labs.

Do 30/12 o vi khac: ~30 phien coc 20 da tra, giua ~8 voucher, 12 phien tu 10 voucher, 900-2300 khoi. Luat khac giu nguyen:
>= 80% PAID, cho trong, giu 5 FLOP sau coc + phi (FORK_LONG_ROOM). Chi mo LIMIT phien (mac dinh 1) roi dung de chu vi xem ket qua."""
import os
import time

MODEL = "0x7cc5e6b564d0c7ab77e8e0dbfe7a9ee7b1cbd70eb861e1f82bfed9ed398920f9"
SLUG = "deepseek-ai/deepseek-v4.1-flash-1017"
MINERS = {"5HETEpqnNqZtuxaYZymYew5pNDJ8icWJwuLFxDPHirCnF9p3": "fleet-miner-06.tail757879.ts.net",
          "5EA9HpfBdWQZ6JxSyCwzd3QU84gmkkumSwoBt6TYXw6ouPgg": "fleet-miner-11.tail757879.ts.net"}
TURNS = 140
LOCK = 1800                      # offer khoa ngan hon thi khong du gio cho phien dai (hai miner nay chao 2400 khoi)
EXTRA_SEC = 11_000               # loi chua ~120-140 s moi luot; han thuong 7200 s chi vua ~50 luot (timeout job: 345 phut)
COUNT_MIN = 5                    # 31/12 chieu: hai miner ha coc 20 -> 14; moc cu 15 khong dem phien 14 -> vuot gioi han so phien thu
HOLD = 0                         # 31/12 21:45: khong giu tien cho nua. Tu 03:15 hai miner khong chao gia <= 20 cong khai (25 phut hoi lien
# tuc: 0 offer; chi 5 vi co dinh mo gia 14), cho 5 phut moi luot la mat 1/4 gio san. Moi vong van hoi hai miner nay TRUOC, co la mo.
_since = {"at": None}
_used = {"at": 0.0, "n": None}


def top():
    try:
        return max(0.0, float(os.environ.get("FORK_ESCROW_BIG") or 0))
    except ValueError:
        return 0.0


def limit():
    try:
        return int(os.environ.get("FORK_BIG_LIMIT") or 1)
    except ValueError:
        return 0


def ours(miner, model):
    return miner in MINERS and str(model or "") == MODEL


def entries():
    return [(m, MODEL, f"{m} https://{h} {SLUG} {MODEL}") for m, h in MINERS.items()]


def count(rows):
    """So phien coc lon vi da mo voi hai miner nay (tinh ca dang chay va hong)."""
    return sum(1 for r in rows if r.get("miner") in MINERS and int(r.get("escrow") or 0) >= COUNT_MIN * 10 ** 18)


def used(req=None, now=None, sleep=time.sleep):
    """So phien coc lon da mo; None = khong doc duoc (khi do KHONG mo)."""
    now = time.time() if now is None else now
    if _used["n"] is not None and now - _used["at"] <= 60:
        return _used["n"]
    import requests

    import fork_strict as fs
    for i in range(4):
        try:
            r = (req or requests.get)(f"{fs.EXP}/compute-channels", params={"agent": fs.WALLET, "limit": 100}, timeout=fs.TRY_TIMEOUT)
            j = r.json() if r.ok else None
            if fs.valid(j):
                _used.update(at=now, n=count(j["data"]))
                return _used["n"]
        except (requests.RequestException, ValueError, TypeError):
            pass
        if i < 3:
            sleep(2)
    return None


def phase(room, now, used_fn=used):
    """'mo' = tim cach mo phien coc lon; 'cho' = chua mo gi (khong doc duoc explorer); '' = chay nhu cu."""
    t = top()
    if not t or room < t:
        return ""
    if _since["at"] is None:
        _since["at"] = now
    n = used_fn()
    if n is None:
        return "cho" if holding(now) else ""
    return "mo" if n < limit() else ""


def holding(now):
    """True trong HOLD giay dau cua luot chay: con giu tien cho phien coc lon."""
    return _since["at"] is not None and now - _since["at"] < HOLD


def fits(rows):
    """Offer <= tran, du dai va cho nhieu luot."""
    for r in rows or []:
        try:
            o = r["offer"]
            if int(o["minEscrow"]) <= top() * 10 ** 18 and int(o["maxDuration"]) >= LOCK and int(o["maxTurns"]) >= 28:
                return min(TURNS, int(o["maxTurns"]))
        except (KeyError, TypeError, ValueError):
            continue
    return 0


