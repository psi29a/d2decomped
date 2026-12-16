# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004818f0 in game.exe 1.14d.

# gaps-runs: FUN_004818f0
"""
from _leaf_rig import P, main


def model(c):
    """Read byte +62 at stride 142. Invalid indices use a synthetic mapped low page. Zero extended."""
    base = P if c.i % 5 else 0
    index = c.i % 6 - 1
    c.c = index
    c.put(0x7bc9a0, base)
    c.put(0x7bc9a4, 3)
    if not base:
        return 0
    record = P + 142 * index if 0 <= index < 3 else 0
    c.put(record + 62, c.v, 1)
    return (c.v & 255)


if __name__ == "__main__":
    main(0x004818f0, 42, 0, model)
