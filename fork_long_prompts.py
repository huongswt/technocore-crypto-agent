"""Fork 17/12: de bai DAI cho phien direct.

Tu khoang 22:00 16/12 voucher tinh theo compute thuc dung (prompt + token tra loi), khong theo tien coc nua
(do tren chain: coc 5000 -> 0.00004 voucher; coc ~5 voi prompt dai -> ~0.02). Chu vi chot: coc nho, prompt
~3000 tu, max token, nhieu phien.

Moi de = mot doan van ban THAT (ma nguon / tai lieu cua chinh repo, khoang FORK_LONG_PROMPT_WORDS tu) + mot
yeu cau phan tich cu the, tra loi dai. Khong dung chu dem vo nghia: day la viec suy luan that tren tai lieu that.
"""
import glob
import os
import time

TASKS = [
    "Explain in detail what this code does, section by section. Then list every bug, edge case or race "
    "condition you can find, and for each one give a corrected version of the code.",
    "Write a thorough code review of this file excerpt: correctness, error handling, readability, performance "
    "and security. Quote the exact lines you comment on and propose concrete rewrites.",
    "Write a complete pytest test suite for the functions in this excerpt, covering normal cases, edge cases "
    "and failure paths. Explain what each test checks.",
    "Produce developer documentation for this excerpt: purpose, inputs and outputs of every function, the "
    "state it reads and writes, and a step-by-step walkthrough of the main flow with examples.",
    "Refactor this excerpt for clarity and testability. Show the full refactored code and explain every "
    "change and why it keeps the original behaviour.",
    "Identify the implicit assumptions this code makes about its environment (network, time, money, external "
    "APIs). For each one, describe how it could fail in production and how to make the code robust.",
]


def _corpus(root: str) -> list:
    files = sorted(f for f in glob.glob(os.path.join(root, "*.py")) + glob.glob(os.path.join(root, "*.md"))
                   if not os.path.basename(f).startswith(("test_", "fork_long_prompts")))
    out = []
    for f in files:
        try:
            out.append((os.path.basename(f), open(f, encoding="utf-8", errors="ignore").read().splitlines()))
        except OSError:
            pass
    return out


def _chunks(corpus, words: int):
    for name, lines in corpus:
        start, buf, n = 0, [], 0
        for i, ln in enumerate(lines):
            buf.append(ln)
            n += len(ln.split())
            if n >= words:
                yield name, start + 1, i + 1, "\n".join(buf)
                start, buf, n = i + 1, [], 0
        if n >= int(words * 0.95):
            yield name, start + 1, len(lines), "\n".join(buf)


def build(n: int = 60, words: int = 3000, root: str = None, now: float = None) -> list:
    """n de dai, moi de ~`words` tu van ban + 1 yeu cau. Xoay theo gio de moi luot dung doan khac nhau."""
    root = root or os.path.dirname(os.path.abspath(__file__))
    ch = list(_chunks(_corpus(root), max(200, int(words))))
    if not ch:
        return []
    off = int((time.time() if now is None else now) // 3600)   # now=0 la gio hop le (truoc: `now or` coi 0 la khong co)
    out = []
    for k in range(min(n, len(ch))):
        name, a, b, text = ch[(off + k) % len(ch)]
        task = TASKS[(off + k) % len(TASKS)]
        out.append(f"{task}\n\nFile: {name}, lines {a}-{b}.\n\n```\n{text}\n```\n\n"
                   "Be exhaustive and detailed; a long, complete answer is expected.")
    return out


if __name__ == "__main__":
    p = build()
    print(len(p), [len(x.split()) for x in p[:5]])
