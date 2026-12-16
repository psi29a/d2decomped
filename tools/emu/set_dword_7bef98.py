# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00498e90 in game.exe 1.14d.

# gaps-runs: FUN_00498e90
"""
from _leaf_rig import main


def model(c):
    """Store 1 at 0x7bef98."""
    c.store(0x7bef98, 1)
    return c.a


if __name__ == "__main__":
    main(0x00498e90, 11, 0, model)
