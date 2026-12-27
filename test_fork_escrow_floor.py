"""27/12: miner doi 0.1 FLOP bi bo oan vi hai noi doc coc ra hai so (0.1 va 0.5). San 0.5 phai giong nhau o moi noi."""
import pathlib
import shutil
import subprocess
import sys

CODE = '''
import flop_direct as fd
from decimal import Decimal
M = "5HSoeMnAsMNN1UPMZWmt9RrE4UbsP3Z7QtwRa6UjkrjwXkx6"; H = "0x" + "ab" * 32
def row(e):
    return {"offer": {"miner": M, "modelHash": H, "maxTurns": 8, "minEscrow": str(int(Decimal(e) * 10**18)), "precision": "q", "maxDuration": 1200}}
for e, want in (("0.1", "0.5"), ("0.5", "0.5"), ("1.15", "1.15")):
    r = [row(e)]
    esc = fd.choose_escrow(r, M, H, Decimal("1.25"))[0]
    assert Decimal(esc) == Decimal(want) == fd.pick_offer(r, M, H)[0]["min_escrow"], (e, esc)
    assert r[0]["offer"]["minEscrow"] == str(int(Decimal(e) * 10**18))      # offer da ky: khong duoc sua
assert fd.choose_escrow([row("7")], M, H, Decimal("1.25"))[0] is None
assert fd.choose_escrow([], M, H, Decimal("1.25"))[0] is None
print("DUNG")
'''


def test_floor_is_the_same_everywhere(tmp_path):
    here = pathlib.Path(__file__).parent
    for f in [*here.glob("*.py"), *here.glob("fork_*.txt"), *here.glob("fork_*.cjs")]:
        shutil.copy(f, tmp_path)
    env = {**__import__("os").environ, "PYTHONIOENCODING": "utf-8"}
    p = subprocess.run([sys.executable, "fork_patch.py"], cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8")
    assert "san coc choose_escrow applied" in p.stdout, p.stdout + p.stderr
    r = subprocess.run([sys.executable, "-c", CODE], cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8")
    assert "DUNG" in r.stdout, r.stdout + r.stderr
