# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00659e30 in game.exe 1.14d.

# gaps-runs: FUN_00659e30
"""
from _leaf_rig import main


def model(c):
    """Return base plus twelve times signed in-range argument else zero."""
    # Cross the word boundary on both sides of the signed limit.
    indices = (-1, 0, 1, 2, 3, 4, 5, -0x80000000, 0x10000, 0x10001, 0x7ffffffe)
    counts = (3, 0, -1, 1, 5, 0x10001, 0x7fffffff)
    count = counts[(c.i // len(indices)) % len(counts)]
    idx = indices[c.i % len(indices)]
    c.args = (idx,)
    if idx < 0:
        return 0
    c.put(0x96c7b8, count)
    if idx >= count:
        return 0
    c.put(0x96c7b4, c.q)
    return c.q + 12 * idx


if __name__ == "__main__":
    main(0x00659e30, 40, 4, model)
