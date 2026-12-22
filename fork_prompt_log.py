"""Fork 22/12: hai phien direct chay song song KHONG duoc gui cung de (chu vi 22/12) + ghi SO THU TU cau hoi.

Loi private chia de cho cac phien song song o cho fork khong doc duoc, nen chan o dau ra: boc ham chay CLI, tim cau nao
cua bo de nam trong lenh / bien moi truong / tep trong thu muc lam viec. Trung voi phien DANG chay -> thay bang cau khac
chua dung truoc khi goi CLI. Chi IN SO THU TU: khong in noi dung, khong in gia tri bien moi truong, khong dong toi
keystore. Loi gi cung chay lenh goc.
"""
import json
import os
import threading
import time

MAX_FILE = 2_000_000
_lock, _live, _used = threading.Lock(), {}, set()


def load(path="fork_prompts.txt"):
    """Bo de cua agent, cung thu tu: fork_prompts.txt roi FLOP_GATEWAY_PROMPTS, FLOP_GATEWAY_PROMPTS_2."""
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            out = [p.strip() for p in f if p.strip() and not p.startswith("#")]
    except OSError:
        pass
    for name in ("FLOP_GATEWAY_PROMPTS", "FLOP_GATEWAY_PROMPTS_2"):
        out += [p.strip() for p in os.environ.get(name, "").split("|") if p.strip()]
    return list(dict.fromkeys(out))


def _forms(q):
    """(nguyen van, JSON ascii, JSON utf-8) cua mot cau."""
    return q, json.dumps(q)[1:-1], json.dumps(q, ensure_ascii=False)[1:-1]


def find(texts, qs) -> list:
    """So thu tu (tu 1) cac cau co mat trong `texts` (nguyen van hoac dang JSON)."""
    return [i for i, q in enumerate(qs, 1) if any(f in t for t in texts for f in set(_forms(q)))]


def _swap(text, old, new):
    # JSON truoc: cau co dau " / ky tu dac biet thi dang JSON khac nguyen van, thay dung dang moi giu JSON hop le.
    fo, fn = _forms(old), _forms(new)
    if fo[0] != fo[1] or fo[0] != fo[2]:
        for k in (1, 2):
            if fo[k] != fo[0]:
                text = text.replace(fo[k], fn[k])
    elif text.lstrip()[:1] in ("{", "["):
        return text.replace(fo[0], fn[1])
    return text.replace(fo[0], fn[0])


def _work_paths(cmd):
    """Tep van ban trong thu muc gan vao /work (tru keystore)."""
    out = []
    for a in cmd:
        a = str(a)
        if not a.endswith(":/work"):
            continue
        d = a[:-len(":/work")]
        for n in sorted(os.listdir(d)):
            p = os.path.join(d, n)
            if "keystore" not in n.lower() and os.path.isfile(p) and os.path.getsize(p) <= MAX_FILE:
                out.append(p)
    return out


def _read(p):
    with open(p, encoding="utf-8", errors="surrogateescape", newline="") as f:
        return f.read()


def describe(cmd, env, qs):
    """(cac so cau, miner) cua mot lenh phien; None neu khong phai lenh mang de."""
    if not isinstance(cmd, (list, tuple)) or "import" in cmd:
        return None
    args = [str(a) for a in cmd]
    ids = find(args + [str(v) for v in (env or {}).values()], qs) or find([_read(p) for p in _work_paths(args)], qs)
    if not ids:
        return None
    miner = args[args.index("--miner") + 1][:8] if "--miner" in args[:-1] else "?"
    return ids, miner


def replace(cmd, env, old, new):
    """Lenh + bien moi truong moi voi cau `old` thanh `new`; tep trong /work sua tai cho."""
    cmd2 = [_swap(a, old, new) if isinstance(a, str) else a for a in cmd]
    env2 = {k: _swap(v, old, new) if isinstance(v, str) else v for k, v in env.items()} if env else env
    if cmd2 == list(cmd) and env2 == env:
        for p in _work_paths(cmd):
            t = _read(p)
            t2 = _swap(t, old, new)
            if t2 != t:
                with open(p, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
                    f.write(t2)
    return cmd2, env2


def _fresh(i, qs, busy):
    """Cau thay cho cau so i: bat dau tu nua vong ben kia (khong dam vao cac cau ke tiep loi sap dung)."""
    n = len(qs)
    order = [(i - 1 + n // 2 + k) % n + 1 for k in range(n)]
    return next((j for j in order if j not in busy and j not in _used), None) or next(
        (j for j in order if j not in busy), None)


def _span(ids):
    """[292..296] -> '#292-296'; khong lien nhau -> '#1,#9'."""
    if len(ids) > 1 and ids == list(range(ids[0], ids[0] + len(ids))):
        return f"#{ids[0]}-{ids[-1]}"
    return ",".join(f"#{i}" for i in ids[:6])


def wrap(once, qs=None, log=print):
    qs = load() if qs is None else qs

    def run(cmd, *a, **kw):
        key, cmd0, a0, kw0 = object(), cmd, a, dict(kw)
        try:
            pos = bool(a) and isinstance(a[0], dict)
            env = a[0] if pos else kw.get("env_extra")
            d = describe(cmd, env, qs)
            if d:
                ids, note, swapped, left = list(d[0]), "", 0, 0
                with _lock:
                    busy, other = set().union(*_live.values()) if _live else set(), len(_live)
                    for i in [x for x in ids if x in busy]:
                        j = _fresh(i, qs, busy | set(ids))
                        if j is None:
                            left += 1
                            continue
                        cmd, env = replace(cmd, env, qs[i - 1], qs[j - 1])
                        ids[ids.index(i)] = j
                        swapped += 1
                    _live[key] = set(ids)
                    _used.update(ids)
                if swapped or left:
                    note = f", TRUNG DE {swapped + left} cau -> da doi {swapped}"
                if pos:
                    a = (env,) + tuple(a[1:])
                elif "env_extra" in kw:
                    kw["env_extra"] = env
                log(f"[fork-de] {time.strftime('%H:%M:%S', time.gmtime())}Z cau {_span(ids)} "
                    f"({other} phien khac dang chay{note})", flush=True)
        except Exception as e:
            cmd, a, kw = cmd0, a0, kw0
            log(f"[fork-de] khong do duoc ({type(e).__name__})", flush=True)
        try:
            return once(cmd, *a, **kw)
        finally:
            with _lock:
                _live.pop(key, None)
    return run
