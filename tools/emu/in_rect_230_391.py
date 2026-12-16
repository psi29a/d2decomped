# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004a2610 in game.exe 1.14d.

# gaps-runs: FUN_004a2610
"""
from _leaf_rig import main


def model(c):
    """Set AL for inclusive rectangle (230, 391) through (259, 423)."""
    xs = (229, 230, 259, 260, 230 + 0x10000, 259 + 0x80000000)
    ys = (390, 391, 423, 424, 391 + 0x10000, 423 + 0x80000000)
    if c.i < len(xs) * len(ys):
        c.a, c.c = xs[c.i % len(xs)], ys[c.i // len(xs)]
    else:
        c.a = 230 + (c.i % 32) - 1
        c.c = 391 + (c.i * 11 % 35) - 1
    inside = 230 <= c.a <= 259 and 391 <= c.c <= 423
    return ((c.a - 230) & ~255) | int(inside)


if __name__ == "__main__":
    main(0x004a2610, 27, 0, model)
