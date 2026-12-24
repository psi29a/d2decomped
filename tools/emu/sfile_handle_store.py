# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00415930 in game.exe 1.14d.

# gaps-runs: 00415930
"""
from _leaf_rig import main


def model(c):
    """Store ECX into the slot EAX points at and answer 1 (storm-file.md's convention)."""
    c.a = c.p
    c.c = c.v
    c.store(c.p, c.v)
    return 1


if __name__ == "__main__":
    main(0x00415930, 8, 0, model)