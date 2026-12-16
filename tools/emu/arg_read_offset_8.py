# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0042e680 in game.exe 1.14d.

# gaps-runs: FUN_0042e680
"""
from _leaf_rig import main


def model(c):
    """Read dword at argument plus 8."""
    c.args = (c.p,)
    c.put(c.p + 8, c.v)
    return c.v


if __name__ == "__main__":
    main(0x0042e680, 13, 4, model)
