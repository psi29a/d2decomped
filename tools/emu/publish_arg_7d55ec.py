# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004f9180 in game.exe 1.14d.

# gaps-runs: FUN_004f9180
"""
from _leaf_rig import main


def model(c):
    """Copy the stack argument to 0x7d55ec and EAX."""
    c.args = (c.v,)
    c.store(0x7d55ec, c.v)
    return c.v


if __name__ == "__main__":
    main(0x004f9180, 15, 4, model)
