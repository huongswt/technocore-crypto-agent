"""Fork 28/12 (chu vi: "them nhom do, uu tien mo nhieu luot"): nhom miner da co phien 20-100M G_n o vi khac.

Goi loi MOT lan rieng voi FLOP_DIRECT_TURNS tinh theo suc miner. Khong mo duoc -> chay nhu cu voi cac miner KHAC (8 luot).
Moi luat (>= 80% PAID, cho trong, coc <= tran, giu 5 FLOP...) van nhu cu: nhom nay chi doi THU TU va SO LUOT."""
import os
import re

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fork_long_group.txt")
GN_PER_TURN = 1_440_000          # do 26-28/12: 8 luot (120 KB, 256 token) = 11.47M G_n
MARGIN = 420                     # khoi chua cho dong kenh (PREPARE_CLOSE 600 s = 300 khoi) + chot
SEC_PER_BLOCK = 2.0              # do 27/12: 1028 khoi trong 2073 s
SAFE = 16                        # cau dao: nhom vua lam hong 2 kenh cua vi -> toi da 16 luot (fork_strict.long_ok)
MOST = 30                        # loi rieng nhan 1..32 (tac gia xac nhan 28/12; log 14:42 "loi tu nhan 25: co")
CORE_LOCK = 1800                 # loi tu chon 30 luot (FAST_TURNS=long30) khi MOI offer dung duoc dai tu 1800 khoi va miner du nhanh
DEAR_TURNS = 28                  # 30/12 chu vi: coc tren 1.5 (toi 4) chi cho phien tu 28 luot
DEAR_MOST = 64                   # 30/12: vi song bang faucet kiem 30-40 voucher/ngay nho kenh 100-230M G_n; nhom nay coc 3-4 da dat 60-156M
DEAR_GN_PER_TURN = 1_650_000     # do 30/12: 20-23 luot = 1.56-1.62M G_n/luot (ngu canh dai dan)
DEAR_WAIT = 6600                 # 31/12: miner fork_long_extra.txt coc ~3 FLOP: 496/519 PAID, giua 98 phut va 92M G_n; cho 4500 s chi vua 32 luot
MIN_TURNS = 12                   # duoi muc nay khong dang mot lan goi rieng


def members(path=None):
    """[dia chi] theo thu tu trong tep; loi -> []."""
    try:
        t = open(path or FILE, encoding="utf-8").read()
    except OSError:
        return []
    return list(dict.fromkeys(m.group(1) for m in re.finditer(r"^(5[1-9A-HJ-NP-Za-km-z]{47})\b", t, re.M)))


def turn_members():
    """31/12: nhom cua chu vi + miner cac vi dau bang chay phien dai (fork_long_extra.txt). Chi dung de cho NHIEU LUOT;
    chu vi 31/12 "Cho coc toi 4": ca nhom nay duoc coc toi 4 FLOP cho phien tu 28 luot. Muc PAID 70% van chi danh cho members()."""
    return list(dict.fromkeys(members() + members(os.path.join(os.path.dirname(FILE), "fork_long_extra.txt"))))


def extra_entries(have, pool=None):
    """[(dia chi, model hash, muc)] miner nhom chua co trong danh sach cua luot. 28/12 04:40Z: 3pale/4pale/6pale.boarders chao 1 FLOP
    lien tuc nhung danh sach chot tu dau luot, luc do ho 68-69% PAID -> khong ai hoi. Luat duoc kiem lai ngay khi thay offer."""
    from fork_strict import MODEL_14B
    try:
        lines = open(pool or os.path.join(os.path.dirname(FILE), "fork_miner_pool.txt"), encoding="utf-8").read().splitlines()
    except OSError:
        return []
    host = {p[0]: p[1] for p in (l.split() for l in lines if l[:1] == "5") if len(p) >= 2}
    return [(m, MODEL_14B, f"{m} https://{host[m]} qwen/qwen3-14b {MODEL_14B}") for m in turn_members() if m in host and m not in have]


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


def need(miner, core=None):
    """Toc do toi thieu (G_n/khoi) de loi tu chon 30 luot, theo hai danh sach trong loi rieng (khong co thi coi nhu may khac)."""
    if core is None:
        try:
            import flop_direct as core
        except Exception:
            core = object()
    if miner in str(getattr(core, "LONG_FIRST_MINERS", "")):
        return 18000
    return 12000 if miner in str(getattr(core, "LONG_BACKUP_MINERS", "")) else 30000


def core_long(miner, pace, lock):
    """True khi du kien loi tu dung 30 luot voi miner nay."""
    return str(os.environ.get("FLOP_DIRECT_FAST_TURNS") or "").startswith("long") and lock >= CORE_LOCK and pace >= need(miner)


def plan(hits, fn, cap_flop, timeout, pace_of, group=None, most=None):
    """[(cac muc cua nhom, so luot)] tu nhieu xuong it; so luot 0 = de loi tu chon (30). Moi bac dung so luot ma MOI miner deu kip."""
    group = set(turn_members() if group is None else group)
    most = MOST if most is None else most
    got, own = [], []
    for h in hits:
        if h[0] in group:
            try:
                pace, lock = pace_of(h[0]), lock_of(fn(h[0], h[1]), cap_flop)
                n = turns_for(pace, lock, timeout, most)
                if n > SAFE:                     # phien rat dai: tinh toc do that cham hon 10% cho chac
                    n = max(SAFE, turns_for(pace * 0.9, lock, timeout, most))
                # 29/12: de loi tu chon thi loi chi dung 8 luot (17:27 5HpfwAa7: 11.5M G_n; phien tu dat 18-19 luot: 26-27M)
                if n < MIN_TURNS and most > SAFE and core_long(h[0], pace, lock):
                    own.append(h)
                    continue
            except Exception:
                n = 0
            if n >= MIN_TURNS:
                got.append((h, n))
    out, top = [(own, 0)] if own else [], 10 ** 9
    for low in (24, SAFE + 1, SAFE, MIN_TURNS):
        tier = [(h, n) for h, n in got if low <= n < top]
        top = low
        if tier:
            out.append(([h for h, _ in tier], min(n for _, n in tier)))
    return out


def chosen(lines):
    """So luot loi that su dung, doc tu dong log mo phien cua loi; None = chua toi buoc mo."""
    got = [int(m.group(1)) for m in (re.search(r"\((\d+) lượt tối đa", str(x)) for x in lines) if m]
    return got[-1] if got else None


def dear_turns(pace, lock, timeout):
    """So luot cho phien coc cao: hon MOST khi miner du nhanh; 0 = khong du DEAR_TURNS."""
    if not pace or not lock:
        return 0
    blocks = min(int(lock), int(timeout / SEC_PER_BLOCK)) - MARGIN
    n = min(DEAR_MOST, int(blocks * pace * 0.9 // DEAR_GN_PER_TURN))
    if n <= MOST:
        n = min(MOST, turns_for(pace * 0.9, lock, timeout, MOST))
    return n if n >= DEAR_TURNS else 0


def dear_wait(miner, wait):
    """Han cho cua phien coc cao: miner cua chu vi giu nhu cu, miner hoc tu vi dau bang cho lau hon (khoa 3600 khoi ~ 7300 s)."""
    return max(wait, DEAR_WAIT) if miner not in members() else wait


def fewer(n):
    """Bac so luot ke duoi n cho phien coc cao khi loi bao khong du gio cua luot; 0 = het bac."""
    return next((x for x in (120, 100, 80, 64, 50, 46, 42, 38, 34, 30, DEAR_TURNS) if x < n), 0)


def lift(config, top=160):
    """Tran 32 luot cua loi (hang so ten co TURN) -> `top`, chi trong lan goi nay. Tra {ten: gia tri cu} de dat lai."""
    g = getattr(config, "__globals__", None) or {}
    old = {k: v for k, v in g.items() if type(v) in (int, float) and v == 32 and "TURN" in k.upper()}
    g.update({k: type(v)(top) for k, v in old.items()})
    return old


def accepted(want, config):
    """So luot cao nhat <= want ma loi nhan (khong bao them loi cau hinh); 0 = khong muc nao."""
    old = os.environ.get("FLOP_DIRECT_TURNS")
    try:
        base = len(config()[1])
        for n in dict.fromkeys([want] + [x for x in (120, 100, 80, 64, 48, 32, 30, 24, 20, 16, 12) if x < want]):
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
