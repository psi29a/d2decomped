# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0050bf40 in game.exe 1.14d.

# gaps-runs: FUN_0050bf40
"""
from _leaf_rig import P, main


def model(c):
    """Read field +20 through 0x7c9148."""
    c.put(0x7c9148, P)
    c.put(P + 20, c.v)
    return c.v


if __name__ == "__main__":
    main(0x0050bf40, 9, 0, model)
