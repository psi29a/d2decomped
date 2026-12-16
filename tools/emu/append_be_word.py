# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00427420 in game.exe 1.14d.

# gaps-runs: FUN_00427420
"""
from _leaf_rig import P, Q, main


def model(c):
    """Append the low word of ECX high byte first and advance the cursor twice."""
    c.a = P
    c.c = c.v
    pos = c.i % 31
    c.put(P + 8, Q)
    c.put(P + 20, pos)
    c.store(Q + pos, c.v >> 8, 1)
    c.store(P + 20, pos + 1)
    c.store(Q + pos + 1, c.v, 1)
    c.store(P + 20, pos + 2)
    return P


if __name__ == "__main__":
    main(0x00427420, 39, 0, model)
