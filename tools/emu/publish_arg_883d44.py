# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0052dfa0 in game.exe 1.14d.

# gaps-runs: FUN_0052dfa0
"""
from _leaf_rig import main


def model(c):
    """Copy the stack argument to 0x883d44 and EAX."""
    c.args = (c.v,)
    c.store(0x883d44, c.v)
    return c.v


if __name__ == "__main__":
    main(0x0052dfa0, 15, 4, model)
