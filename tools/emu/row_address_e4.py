# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00555c90 in game.exe 1.14d.

# gaps-runs: FUN_00555c90
"""
from _leaf_rig import main


def model(c):
    """Return base plus 228 times signed in-range index else zero."""
    # Cross the word boundary on both sides of the signed limit.
    indices = (-1, 0, 1, 2, 3, 4, 5, -0x80000000, 0x10000, 0x10001, 0x7ffffffe)
    counts = (3, 0, -1, 1, 5, 0x10001, 0x7fffffff)
    count = counts[(c.i // len(indices)) % len(counts)]
    index = indices[c.i % len(indices)]
    c.c = index
    if index < 0:
        return 0
    c.put(0x744304, c.p)
    c.put(c.p + 0xbfc, count)
    if index >= count:
        return 0
    c.put(c.p + 0xbf8, c.q)
    return c.q + index * 228


if __name__ == "__main__":
    main(0x00555c90, 36, 0, model)
