# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0044bef0 in game.exe 1.14d.

# gaps-runs: FUN_0044bef0
"""
from _leaf_rig import main


def model(c):
    """Store 1 at 0x7a0658."""
    c.store(0x7a0658, 1)
    return c.a


if __name__ == "__main__":
    main(0x0044bef0, 11, 0, model)
