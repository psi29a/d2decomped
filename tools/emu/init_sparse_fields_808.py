# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00401070 in game.exe 1.14d.

# gaps-runs: FUN_00401070
"""
from _leaf_rig import P, main


def model(c):
    """Install 0x6ff984 and zero fields at +4, +8, +0x408 and +0x808."""
    c.c = P
    c.store(P, 0x6ff984)
    c.store(P + 4, 0)
    c.store(P + 0x808, 0)
    c.store(P + 0x408, 0, 1)
    c.store(P + 8, 0, 1)
    return P


if __name__ == "__main__":
    main(0x00401070, 29, 0, model)
