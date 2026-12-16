# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0042e6a0 in game.exe 1.14d.

# gaps-runs: FUN_0042e6a0
"""
from _leaf_rig import main


def model(c):
    """Store ECX at 0x7795bc."""
    c.store(0x7795bc, c.c)
    return c.a


if __name__ == "__main__":
    main(0x0042e6a0, 7, 0, model)
