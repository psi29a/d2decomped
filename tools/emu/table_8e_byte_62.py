# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004818f0 in game.exe 1.14d.

# gaps-runs: FUN_004818f0
"""
from _leaf_rig import main


def model(c):
    """Read byte +62 at stride 142. Invalid indices use a synthetic mapped low page. Zero extended."""
    base = c.p if c.i % 5 else 0
    count = (3, 0, -1, 1, 5, 0x7fffffff)[(c.i // 8) % 6]
    index = (-1, 0, 1, 2, 3, 4, 5, -0x80000000)[c.i % 8]
    c.c = index
    c.put(0x7bc9a0, base)
    c.put(0x7bc9a4, count)
    if not base:
        return 0
    record = c.p + 142 * index if 0 <= index < count else 0
    c.put(record + 62, c.v, 1)
    return (c.v & 255)


if __name__ == "__main__":
    main(0x004818f0, 42, 0, model)
