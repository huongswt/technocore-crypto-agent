"""Fork 28/12 (chu vi: "them nhom do, uu tien mo nhieu luot"): nhom miner da co phien 20-100M G_n o vi khac.

Loi rieng khong biet gia tri `long30` nen moi kenh van dung o 8 luot. Voi miner trong nhom dang chao offer vua tran, bot
goi loi MOT lan rieng voi FLOP_DIRECT_TURNS tinh theo suc miner; khong mo duoc -> chay nhu cu (8 luot).
Moi luat (>= 80% PAID, cho trong, coc <= tran, giu 5 FLOP...) van nhu cu: nhom nay chi doi THU TU va SO LUOT."""
import os
import re

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fork_long_group.txt")
GN_PER_TURN = 1_440_000          # do 26-28/12: 8 luot (120 KB, 256 token) = 11.47M G_n
MARGIN = 420                     # khoi chua cho dong kenh (PREPARE_CLOSE 600 s = 300 khoi) + chot
SEC_PER_BLOCK = 2.0              # do 27/12: 1028 khoi trong 2073 s
MIN_TURNS = 12                   # duoi muc nay khong dang mot lan goi rieng


def members(path=None):
    """[dia chi] theo thu tu trong tep; loi -> []."""
    try:
        t = open(path or FILE, encoding="utf-8").read()
    except OSError:
        return []
    return list(dict.fromkeys(m.group(1) for m in re.finditer(r"^(5[1-9A-HJ-NP-Za-km-z]{47})\b", t, re.M)))


def turns_for(pace, lock, timeout, most=None):
    """So luot kip chot: theo toc do that G_n/khoi cua miner, trong han khoa cua kenh va han cho cua phien."""
    most = int(os.environ.get("FORK_GROUP_TURNS") or 30) if most is None else most
    if not pace or not lock:
        return 0
    blocks = min(int(lock), int(timeout / SEC_PER_BLOCK)) - MARGIN
    return max(0, min(most, int(blocks * pace // GN_PER_TURN)))


def lock_of(rows, cap_flop):
    """Han khoa NGAN nhat trong cac offer vua tran (khong biet loi chon offer nao)."""
    out = []
    for r in rows or []:
        try:
            o = r["offer"]
            if int(o["minEscrow"]) <= int(cap_flop * 10 ** 18) and int(o.get("maxTurns") or 0) >= MIN_TURNS:
                out.append(int(o["maxDuration"]))
        except (KeyError, TypeError, ValueError):
            continue
    return min(out, default=0)


def plan(hits, fn, cap_flop, timeout, pace_of, group=None):
    """(cac muc cua nhom chay duoc nhieu luot, so luot) — so luot theo miner dung dau, chi giu miner kham duoc chung do."""
    group = set(members() if group is None else group)
    got = []
    for h in hits:
        if h[0] in group:
            try:
                n = turns_for(pace_of(h[0]), lock_of(fn(h[0], h[1]), cap_flop), timeout)
            except Exception:
                n = 0
            if n >= MIN_TURNS:
                got.append((h, n))
    if not got:
        return [], 0
    n = max(x[1] for x in got)
    return [h for h, k in got if k >= n], n


def accepted(want, config):
    """So luot cao nhat <= want ma loi nhan (khong bao them loi cau hinh); 0 = khong muc nao."""
    old = os.environ.get("FLOP_DIRECT_TURNS")
    try:
        base = len(config()[1])
        for n in dict.fromkeys([want] + [x for x in (24, 20, 16, 12) if x < want]):
            os.environ["FLOP_DIRECT_TURNS"] = str(n)
            cfg, errs = config()
            if len(errs) <= base:
                seen = {k: v for k, v in cfg.items() if "turn" in str(k).lower() and isinstance(v, (int, float))}
                return n, seen
        return 0, {}
    finally:
        if old is None:
            os.environ.pop("FLOP_DIRECT_TURNS", None)
        else:
            os.environ["FLOP_DIRECT_TURNS"] = old
