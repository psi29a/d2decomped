# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0042e690 in game.exe 1.14d.

# gaps-runs: FUN_0042e690
"""
from _leaf_rig import main


def model(c):
    """Read dword at argument plus 12."""
    c.args = (c.p,)
    c.put(c.p + 12, c.v)
    return c.v


if __name__ == "__main__":
    main(0x0042e690, 13, 4, model)
