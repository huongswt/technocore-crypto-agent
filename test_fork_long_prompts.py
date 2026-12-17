import fork_long_prompts as f


def test_build_long_prompts():
    p = f.build(10, 3000)
    assert len(p) == 10
    assert all(len(x.split()) > 1000 for x in p)
    assert len(set(p)) == 10


def test_rotates_by_hour():
    assert f.build(3, 3000, now=0)[0] != f.build(3, 3000, now=3600)[0]
