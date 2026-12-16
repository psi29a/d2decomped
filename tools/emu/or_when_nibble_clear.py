# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00554650 in game.exe 1.14d.

# gaps-runs: FUN_00554650
"""
from _leaf_rig import main


def model(c):
    """OR EDX into +96 only when mask 0xf0 is clear."""
    c.c = c.p
    c.put(c.p + 96, c.v)
    if c.v & 0xf0:
        return 0
    c.store(c.p + 96, c.v | c.d)
    return 1


if __name__ == "__main__":
    main(0x00554650, 21, 0, model)
