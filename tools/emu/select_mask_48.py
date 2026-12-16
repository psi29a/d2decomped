# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0066ba70 in game.exe 1.14d.

# gaps-runs: FUN_0066ba70
"""
from _leaf_rig import main


def model(c):
    """Selector one returns one, two returns mask 0x80000 from +40, others return zero."""
    c.c = c.p
    mode = (0, 1, 2, 3, 5, 6, 0x10001, 0x10002)[c.i % 8]
    c.put(c.p + 72, mode)
    if mode != 2:
        return int(mode == 1)
    c.put(c.p + 40, c.v)
    return c.v & 0x80000


if __name__ == "__main__":
    main(0x0066ba70, 31, 0, model)
