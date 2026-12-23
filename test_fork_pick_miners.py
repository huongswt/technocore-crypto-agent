import fork_pick_miners as p

NOW = 10_000_000_000.0


def ch(esc, status, age_min=60):
    return {"openedAt": NOW - age_min * 6e4, "escrow": str(int(esc * 1e18)), "paymentStatus": status}


def test_qwen3_32b_excluded_by_default():
    assert any(x in "qwen/qwen3-32b-fp8" for x in p.EXCLUDE_MODELS)
    assert not any(x in "qwen/qwen3-14b" for x in p.EXCLUDE_MODELS)


def test_last_paid_picks_newest_paid():
    rows = [{"paymentStatus": "PAID", "updatedAt": 5}, {"paymentStatus": "REFUNDED", "updatedAt": 9},
            {"paymentStatus": "PAID", "openedAt": 7}]
    assert p.last_paid(rows) == 7


def test_model_size_prefers_bigger():
    assert p.model_size("5A https://x qwen/qwen3-14b 0x1") == 14.0
    assert p.model_size("5A https://x qwen/qwen3-4b 0x1") == 4.0
    assert p.model_size("5A https://x") == 0.0


def test_min_model_default_14():
    assert p.MIN_MODEL_B == 14.0


def own(m, pay, h, status="open"):
    return {"miner": m, "paymentStatus": pay, "status": status, "openedAt": NOW - h * 36e5}


def test_failed_for_us_counts_stuck_locked():
    rows = [own("moi_hong", "LOCKED", 3), own("dang_chay", "LOCKED", 0.4), own("dang_chot", "LOCKED", 3, "settling"),
            own("het_han", "REFUNDED", 5, "timedout"), own("cu", "LOCKED", 10), own("tot", "PAID", 2, "settled")]
    assert p.failed_for_us(rows, NOW) == {"moi_hong", "het_han"}


def test_failed_for_us_repeat_offender_24h():
    rows = [own("lap", "LOCKED", 17), own("lap", "LOCKED", 29), own("lap_cu", "LOCKED", 25), own("lap_cu", "LOCKED", 30),
            own("xa", "LOCKED", 17), own("xa", "LOCKED", 80), {"miner": "hong"}]
    assert p.failed_for_us(rows, NOW) == {"lap"}
