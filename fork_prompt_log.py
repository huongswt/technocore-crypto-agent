"""Fork 22/12: ghi SO THU TU cau hoi cua moi phien direct, de biet hai phien song song co trung de khong.

Loi private chia de cho cac phien song song o cho fork khong doc duoc, nen do o dau ra: boc ham chay CLI, tim cau nao
cua fork_prompts.txt nam trong lenh / bien moi truong / tep trong thu muc lam viec. Chi IN SO THU TU: khong in noi dung,
khong in gia tri bien moi truong, khong dong toi keystore. Chi doc — khong doi lenh, loi gi cung bo qua.
"""
import json
import os
import threading
import time

MAX_FILE = 2_000_000
_lock, _live = threading.Lock(), {}


def load(path="fork_prompts.txt"):
    try:
        with open(path, encoding="utf-8") as f:
            return [p.strip() for p in f if p.strip() and not p.startswith("#")]
    except OSError:
        return []


def find(texts, qs) -> list:
    """So thu tu (tu 1) cac cau co mat trong `texts` (nguyen van hoac dang JSON)."""
    forms = [(i, {q, json.dumps(q)[1:-1], json.dumps(q, ensure_ascii=False)[1:-1]}) for i, q in enumerate(qs, 1)]
    return [i for i, fs in forms if any(f in t for t in texts for f in fs)]


def _work_files(cmd):
    """Tep van ban trong thu muc gan vao /work (tru keystore)."""
    out = []
    for a in cmd:
        a = str(a)
        if not a.endswith(":/work"):
            continue
        d = a[:-len(":/work")]
        for n in sorted(os.listdir(d)):
            p = os.path.join(d, n)
            if "keystore" in n.lower() or not os.path.isfile(p) or os.path.getsize(p) > MAX_FILE:
                continue
            with open(p, encoding="utf-8", errors="ignore") as f:
                out.append(f.read())
    return out


def describe(cmd, env, qs):
    """(cac so cau, miner) cua mot lenh phien; None neu khong phai lenh mang de."""
    if not isinstance(cmd, (list, tuple)) or "import" in cmd:
        return None
    args = [str(a) for a in cmd]
    ids = find(args + [str(v) for v in (env or {}).values()], qs) or find(_work_files(args), qs)
    if not ids:
        return None
    miner = args[args.index("--miner") + 1][:8] if "--miner" in args[:-1] else "?"
    return ids, miner


def wrap(once, qs=None, log=print):
    qs = load() if qs is None else qs

    def run(cmd, *a, **kw):
        key = object()
        try:
            env = a[0] if a and isinstance(a[0], dict) else kw.get("env_extra")
            d = describe(cmd, env, qs)
            if d:
                with _lock:
                    dup = any(set(d[0]) & set(v) for v in _live.values())
                    other = len(_live)
                    _live[key] = d[0]
                log(f"[fork-de] {time.strftime('%H:%M:%S', time.gmtime())}Z cau #{'+'.join(map(str, d[0][:4]))} miner {d[1]} "
                    f"({other} phien khac dang chay{', TRUNG DE' if dup else ''})", flush=True)
        except Exception as e:
            log(f"[fork-de] khong do duoc ({type(e).__name__})", flush=True)
        try:
            return once(cmd, *a, **kw)
        finally:
            with _lock:
                _live.pop(key, None)
    return run
