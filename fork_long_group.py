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
MOST = 16                        # do 28/12 04:20Z: loi rieng bao loi cau hinh khi > 16. Dat dung 16 de moi miner kip 16 luot cung vao mot lan goi
LONG_MOST = max(MOST, min(30, int(os.environ.get("FORK_LONG_MOST") or 30)))   # 28/12 chu vi: phien 30 luot; dat 16 de tat
MIN_TURNS = 12                   # duoi muc nay khong dang mot lan goi rieng


def members(path=None):
    """[dia chi] theo thu tu trong tep; loi -> []."""
    try:
        t = open(path or FILE, encoding="utf-8").read()
    except OSError:
        return []
    return list(dict.fromkeys(m.group(1) for m in re.finditer(r"^(5[1-9A-HJ-NP-Za-km-z]{47})\b", t, re.M)))


def extra_entries(have, pool=None):
    """[(dia chi, model hash, muc)] miner nhom chua co trong danh sach cua luot. 28/12 04:40Z: 3pale/4pale/6pale.boarders chao 1 FLOP
    lien tuc nhung danh sach chot tu dau luot, luc do ho 68-69% PAID -> khong ai hoi. Luat duoc kiem lai ngay khi thay offer."""
    from fork_strict import MODEL_14B
    try:
        lines = open(pool or os.path.join(os.path.dirname(FILE), "fork_miner_pool.txt"), encoding="utf-8").read().splitlines()
    except OSError:
        return []
    host = {p[0]: p[1] for p in (l.split() for l in lines if l[:1] == "5") if len(p) >= 2}
    return [(m, MODEL_14B, f"{m} https://{host[m]} qwen/qwen3-14b {MODEL_14B}") for m in members() if m in host and m not in have]


def turns_for(pace, lock, timeout, most=None):
    """So luot kip chot: theo toc do that G_n/khoi cua miner, trong han khoa cua kenh va han cho cua phien."""
    most = int(os.environ.get("FORK_GROUP_TURNS") or MOST) if most is None else most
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


def plan(hits, fn, cap_flop, timeout, pace_of, group=None, most=None):
    """[(cac muc cua nhom, so luot)] tu nhieu luot xuong it luot; moi bac dung so luot ma MOI miner trong bac deu kip."""
    group = set(members() if group is None else group)
    most = MOST if most is None else most
    got = []
    for h in hits:
        if h[0] in group:
            try:
                pace, lock = pace_of(h[0]), lock_of(fn(h[0], h[1]), cap_flop)
                n = turns_for(pace, lock, timeout, most)
                if n > MOST:                     # phien rat dai: tinh toc do that cham hon 10% cho chac
                    n = max(MOST, turns_for(pace * 0.9, lock, timeout, most))
            except Exception:
                n = 0
            if n >= MIN_TURNS:
                got.append((h, n))
    out, top = [], 10 ** 9
    for low in (24, MOST + 1, MOST, MIN_TURNS):
        tier = [(h, n) for h, n in got if low <= n < top]
        top = low
        if tier:
            out.append(([h for h, _ in tier], min(n for _, n in tier)))
    return out


def uncapped(config):
    """Boc config() cua loi: loi bao loi cau hinh khi FLOP_DIRECT_TURNS > 16, du offer cua miner nhan toi 1024 luot (do 28/12).
    Chi bo DUNG loi do: doc cau hinh voi 16 luot, neu bot loi thi dat lai so luot muon. Loi khac giu nguyen."""
    def wrapped(*a, **kw):
        cfg, errs = config(*a, **kw)
        old = os.environ.get("FLOP_DIRECT_TURNS")
        try:
            want = int(old or 0)
        except ValueError:
            return cfg, errs
        if not errs or not MOST < want <= LONG_MOST:
            return cfg, errs
        os.environ["FLOP_DIRECT_TURNS"] = str(MOST)
        try:
            cfg2, errs2 = config(*a, **kw)
        finally:
            os.environ["FLOP_DIRECT_TURNS"] = old
        if len(errs2) < len(errs) and isinstance(cfg2, dict) and cfg2.get("turns") == MOST:
            return {**cfg2, "turns": want}, errs2
        return cfg, errs
    wrapped.core = config
    return wrapped


def core_takes(n, config):
    """'co' / 'KHONG': loi rieng (chua noi tran) tu nhan n luot hay khong. 'co' -> uncapped() khong can lam gi."""
    return "co" if accepted(n, getattr(config, "core", config))[0] == n else "KHONG"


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
