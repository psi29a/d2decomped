# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0044dc70 in game.exe 1.14d.

# gaps-runs: FUN_0044dc70
"""
from _leaf_rig import main


def model(c):
    """Copy CL to 0x7a060c."""
    c.store(0x7a060c, c.c, 1)
    return c.a


if __name__ == "__main__":
    main(0x0044dc70, 7, 0, model)
