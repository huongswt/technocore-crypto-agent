"""Fork 26/12: dua fork_guard.cjs vao container CLI cho lenh mo phien, roi in ket qua kiem (khong in giao dich / khoa).

Boc ham `_run` cua flop_direct: chi lenh docker co gan thu muc lam viec vao /work va khong phai `keys import`. Chep tep vao
thu muc do, them -e NODE_OPTIONS=--require=/work/fork_guard.cjs. Loi gi cung chay lenh goc. Tat: FORK_GUARD=off.
"""
import os
import shutil

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fork_guard.cjs")
OPT = "NODE_OPTIONS=--require=/work/fork_guard.cjs"


def prepare(cmd, src=SRC):
    """(lenh moi, tep nhat ky) hoac (cmd, None) neu lenh nay khong can / khong gan duoc."""
    if (os.environ.get("FORK_GUARD") or "on").strip().lower() == "off" or not isinstance(cmd, (list, tuple)):
        return cmd, None
    a = [str(x) for x in cmd]
    if len(a) < 3 or os.path.basename(a[0]) not in ("docker", "docker.exe") or a[1] != "run" or "import" in a:
        return cmd, None
    d = next((x[:-len(":/work")] for x in a if x.endswith(":/work")), "")
    if not d or not os.path.isdir(d) or any("NODE_OPTIONS" in x for x in a):
        return cmd, None
    dst = os.path.join(d, "fork_guard.cjs")
    shutil.copyfile(src, dst)
    os.chmod(dst, 0o644)
    logf = os.path.join(d, "fork_guard.log")
    open(logf, "w").close()
    os.chmod(logf, 0o666)          # container co the chay bang nguoi dung khac
    return list(cmd[:2]) + ["-e", OPT] + list(cmd[2:]), logf


def report(logf, log=print):
    try:
        with open(logf, encoding="utf-8", errors="replace") as f:
            rows = [x.strip()[:200] for x in f if x.strip()]
    except OSError:
        return
    sent = [x for x in rows if not x.startswith("nap node")]
    if sent:
        log("::notice title=fork guard::" + " | ".join(sent[:6]))
    else:
        log(f"[fork guard] {rows[0] if rows else 'khong nap duoc vao CLI'}; khong thay lenh mo nao di qua")


def wrap(once, log=print):
    def run(cmd, *a, **kw):
        logf = None
        try:
            cmd, logf = prepare(cmd)
        except Exception as e:
            log(f"[fork guard] bo qua ({type(e).__name__})")
        try:
            return once(cmd, *a, **kw)
        finally:
            if logf:
                try:
                    report(logf, log)
                except Exception:
                    pass
    return run
