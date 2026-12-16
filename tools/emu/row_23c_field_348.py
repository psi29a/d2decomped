# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004f4110 in game.exe 1.14d.

# gaps-runs: FUN_004f4110
"""
from _leaf_rig import P, Q, main


def model(c):
    """Check signed index and read offset 348 at stride 572 or return zero."""
    index = c.i % 6 - 1
    c.c = index
    base = 0 if index == 0 and c.i % 7 == 0 else Q
    c.put(0x744304, P)
    c.put(P + 0xba0, 3)
    c.put(P + 0xb98, base)
    if not 0 <= index < 3:
        return 0
    row = base + 572 * index
    if not row:
        return 0
    c.put(row + 348, c.v)
    return c.v


if __name__ == "__main__":
    main(0x004f4110, 43, 0, model)
