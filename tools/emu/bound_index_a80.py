# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004e6c50 in game.exe 1.14d.

# gaps-runs: FUN_004e6c50
"""
from _leaf_rig import P, main


def model(c):
    """Return index if nonnegative and below count at +0xa80 else minus one."""
    index = c.i % 6 - 1
    c.c = index
    c.put(0x744304, P)
    c.put(P + 0xa80, 3)
    return index if 0 <= index < 3 else -1


if __name__ == "__main__":
    main(0x004e6c50, 24, 0, model)
