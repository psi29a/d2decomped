# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00427420 in game.exe 1.14d.

# gaps-runs: FUN_00427420
"""
from _leaf_rig import main


def model(c):
    """Append the low word of ECX high byte first and advance the cursor twice."""
    c.a = c.p
    c.c = c.v
    pos = c.i % 31
    c.put(c.p + 8, c.q)
    c.put(c.p + 20, pos)
    c.store(c.q + pos, c.v >> 8, 1)
    c.store(c.p + 20, pos + 1)
    c.store(c.q + pos + 1, c.v, 1)
    c.store(c.p + 20, pos + 2)
    return c.p


if __name__ == "__main__":
    main(0x00427420, 39, 0, model)
