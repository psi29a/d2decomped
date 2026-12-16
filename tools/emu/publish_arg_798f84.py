# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00449dd0 in game.exe 1.14d.

# gaps-runs: FUN_00449dd0
"""
from _leaf_rig import main


def model(c):
    """Copy the stack argument to 0x798f84 and EAX."""
    c.args = (c.v,)
    c.store(0x798f84, c.v)
    return c.v


if __name__ == "__main__":
    main(0x00449dd0, 15, 4, model)
