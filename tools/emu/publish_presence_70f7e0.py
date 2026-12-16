# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00451ab0 in game.exe 1.14d.

# gaps-runs: FUN_00451ab0
"""
from _leaf_rig import main


def model(c):
    """Publish whether field +8 is nonzero and clear field +0x18."""
    c.args = (c.p,)
    c.put(c.p + 8, c.v)
    c.store(0x70f7e0, int(c.v != 0))
    c.store(c.p + 24, 0)
    return c.p


if __name__ == "__main__":
    main(0x00451ab0, 31, 4, model)
