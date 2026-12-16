# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004efc20 in game.exe 1.14d.

# gaps-runs: FUN_004efc20
"""
from _leaf_rig import main


def model(c):
    """Check signed index and read offset 332 at stride 572 or return zero."""
    count = (3, 0, -1, 1, 5, 0x7fffffff)[(c.i // 8) % 6]
    index = (-1, 0, 1, 2, 3, 4, 5, -0x80000000)[c.i % 8]
    c.c = index
    # Separate a null computed row from a null table base.
    # An index of one cancels this synthetic base in 32-bit arithmetic.
    base = c.q
    if index == 0 and c.i % 7 == 0:
        base = 0
    elif index == 1 and c.i % 7 == 0:
        base = (-572) & 0xffffffff
    c.put(0x744304, c.p)
    c.put(c.p + 0xba0, count)
    c.put(c.p + 0xb98, base)
    if not 0 <= index < count:
        return 0
    row = (base + 572 * index) & 0xffffffff
    if not row:
        return 0
    c.put(row + 332, c.v)
    return c.v


if __name__ == "__main__":
    main(0x004efc20, 43, 0, model)
