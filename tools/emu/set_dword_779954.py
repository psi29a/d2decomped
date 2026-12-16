# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0042e6b0 in game.exe 1.14d.

# gaps-runs: FUN_0042e6b0
"""
from _leaf_rig import main


def model(c):
    """Store 1 at 0x779954."""
    c.store(0x779954, 1)
    return c.a


if __name__ == "__main__":
    main(0x0042e6b0, 11, 0, model)
