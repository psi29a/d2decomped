# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004f91a0 in game.exe 1.14d.

# gaps-runs: FUN_004f91a0
"""
from _leaf_rig import main


def model(c):
    """Write second argument at first plus four and return one."""
    c.args = (c.p, c.v)
    c.store(c.p + 4, c.v)
    return 1


if __name__ == "__main__":
    main(0x004f91a0, 21, 8, model)
