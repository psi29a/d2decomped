# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0044c930 in game.exe 1.14d.

# gaps-runs: FUN_0044c930
"""
from _leaf_rig import main


def model(c):
    """Publish ECX and its indexed dword from 0x70ef0c."""
    c.c = c.i % 8
    c.put(0x70ef0c + 4 * c.c, c.v)
    c.store(0x7a0480, c.c)
    c.store(0x7a0484, c.v)
    return c.v


if __name__ == "__main__":
    main(0x0044c930, 19, 0, model)
