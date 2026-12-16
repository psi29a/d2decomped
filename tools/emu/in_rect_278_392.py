# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004a2690 in game.exe 1.14d.

# gaps-runs: FUN_004a2690
"""
from _leaf_rig import main


def model(c):
    """Set AL for inclusive rectangle (278, 392) through (313, 425)."""
    xs = (277, 278, 313, 314, 278 + 0x10000, 313 + 0x80000000)
    ys = (391, 392, 425, 426, 392 + 0x10000, 425 + 0x80000000)
    if c.i < len(xs) * len(ys):
        c.a, c.c = xs[c.i % len(xs)], ys[c.i // len(xs)]
    else:
        c.a = 278 + (c.i % 38) - 1
        c.c = 392 + (c.i * 11 % 36) - 1
    inside = 278 <= c.a <= 313 and 392 <= c.c <= 425
    return ((c.a - 278) & ~255) | int(inside)


if __name__ == "__main__":
    main(0x004a2690, 27, 0, model)
