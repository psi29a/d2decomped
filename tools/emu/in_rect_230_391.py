# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004a2610 in game.exe 1.14d.

# gaps-runs: FUN_004a2610
"""
from _leaf_rig import main


def model(c):
    """Set AL for inclusive rectangle (230, 391) through (259, 423)."""
    c.a = 230 + (c.i % 32) - 1
    c.c = 391 + (c.i * 11 % 35) - 1
    inside = 230 <= c.a <= 259 and 391 <= c.c <= 423
    return ((c.a - 230) & ~255) | int(inside)


if __name__ == "__main__":
    main(0x004a2610, 27, 0, model)
