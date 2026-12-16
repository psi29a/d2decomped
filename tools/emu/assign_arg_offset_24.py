# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004bb990 in game.exe 1.14d.

# gaps-runs: FUN_004bb990
"""
from _leaf_rig import P, main


def model(c):
    """Store argument at ECX plus 24 and return it."""
    c.c = P
    c.args = (c.v,)
    c.store(P + 24, c.v)
    return c.v


if __name__ == "__main__":
    main(0x004bb990, 13, 4, model)
