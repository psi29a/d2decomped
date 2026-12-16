# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004efc20 in game.exe 1.14d.

# gaps-runs: FUN_004efc20
"""
from _leaf_rig import main


def model(c):
    """Check signed index and read offset 332 at stride 572 or return zero."""
    # Cross the word boundary on both sides of the signed limit.
    indices = (-1, 0, 1, 2, 3, 4, 5, -0x80000000, 0x10000, 0x10001, 0x7ffffffe)
    counts = (3, 0, -1, 1, 5, 0x10001, 0x7fffffff)
    count = counts[(c.i // len(indices)) % len(counts)]
    index = indices[c.i % len(indices)]
    c.c = index
    if index < 0:
        return 0
    c.put(0x744304, c.p)
    c.put(c.p + 0xba0, count)
    if index >= count:
        return 0
    # Separate a null computed row from a null table base.
    # An index of one cancels this synthetic base in 32-bit arithmetic.
    cycle = c.i // (len(indices) * len(counts))
    base = c.q
    if index == 0 and cycle % 3 == 1:
        base = 0
    elif index == 1 and cycle % 3 == 2:
        base = (-572) & 0xffffffff
    c.put(c.p + 0xb98, base)
    row = (base + 572 * index) & 0xffffffff
    if not row:
        return 0
    c.put(row + 332, c.v)
    return c.v


if __name__ == "__main__":
    main(0x004efc20, 43, 0, model)
