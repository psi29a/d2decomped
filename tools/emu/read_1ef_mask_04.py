# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0044b850 in game.exe 1.14d.

# gaps-runs: FUN_0044b850
"""
from _leaf_rig import main


def model(c):
    """Return bit 2 in place from byte +0x1ef via 0x7a0438."""
    c.put(0x7a0438, c.p)
    c.put(c.p + 0x1ef, c.v, 1)
    return c.v & 4


if __name__ == "__main__":
    main(0x0044b850, 16, 0, model)
