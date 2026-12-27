"""Fork 26/12: dua fork_guard.cjs vao container CLI cho lenh mo phien, roi in ket qua kiem (khong in giao dich / khoa).

Boc ham `_run` cua flop_direct: moi lenh `docker run` tru `keys import`. Gan them thu muc RIENG vao /forkguard (27/12: lenh
SDK nhieu luot khong gan /work nen ban dau bi bo qua im lang) va them NODE_OPTIONS=--require=/forkguard/fork_guard.cjs.
In o muc warning: GitHub chi giu 10 notice moi buoc, thong bao khac da chiem het (27/12).
Loi gi cung chay lenh goc. Tat: FORK_GUARD=off.
"""
import os
import shutil
import tempfile

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fork_guard.cjs")
REQ = "--require=/forkguard/fork_guard.cjs"
OPT = "NODE_OPTIONS=" + REQ


def prepare(cmd, src=SRC):
    """(lenh moi, tep nhat ky, "") hoac (cmd, None, ly do bo qua; "" = khong can noi)."""
    if (os.environ.get("FORK_GUARD") or "on").strip().lower() == "off" or not isinstance(cmd, (list, tuple)):
        return cmd, None, ""
    a = [str(x) for x in cmd]
    if "import" in a:
        return cmd, None, ""
    if len(a) < 3 or os.path.basename(a[0]) not in ("docker", "docker.exe") or a[1] != "run":
        return cmd, None, "khong phai lenh docker run"
    out = list(cmd)
    if "NODE_OPTIONS" in a:
        return cmd, None, "NODE_OPTIONS lay tu moi truong"
    at = next((i for i, x in enumerate(a) if x.startswith(("NODE_OPTIONS=", "--env=NODE_OPTIONS="))), None)
    d = tempfile.mkdtemp(prefix="forkguard-")
    os.chmod(d, 0o755)             # container co the chay bang nguoi dung khac
    dst = os.path.join(d, "fork_guard.cjs")
    shutil.copyfile(src, dst)
    os.chmod(dst, 0o644)
    logf = os.path.join(d, "fork_guard.log")
    open(logf, "w").close()
    os.chmod(logf, 0o666)
    extra = ["-v", f"{d}:/forkguard"]
    if at is None:
        extra += ["-e", OPT]
    else:
        out[at] = a[at] + " " + REQ
    cap = (os.environ.get("FLOP_DIRECT_MAX_FLOP") or "").strip()
    if cap:                        # 28/12: tran coc cua chu vi, kiem lai ngay truoc khi gui lenh mo
        extra += ["-e", "FORK_ESCROW_MAX=" + cap]
    return out[:2] + extra + out[2:], logf, ""


def report(logf, log=print):
    try:
        with open(logf, encoding="utf-8", errors="replace") as f:
            rows = [x.strip()[:200] for x in f if x.strip()]
    except OSError:
        return
    sent = [x for x in rows if not x.startswith("nap ")]
    if sent:
        log("::warning title=fork guard::" + " | ".join(sent[:6]))
    else:
        log(f"::warning title=fork guard::{'; '.join(rows[:4]) if rows else 'khong nap duoc vao CLI'}; khong thay lenh mo nao di qua")


def wrap(once, log=print):
    def run(cmd, *a, **kw):
        logf = None
        try:
            cmd, logf, why = prepare(cmd)
            if why:
                log(f"::warning title=fork guard::bo qua: {why}")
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
                shutil.rmtree(os.path.dirname(logf), ignore_errors=True)
    return run
