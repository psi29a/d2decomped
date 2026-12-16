# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004be0a0 in game.exe 1.14d.

# gaps-runs: FUN_004be0a0
"""
from _leaf_rig import main


def model(c):
    """Zero extend the word at ECX+0x180748."""
    c.c = c.p
    c.put(c.p + 0x180748, c.v, 2)
    return c.v & 0xffff


if __name__ == "__main__":
    main(0x004be0a0, 8, 0, model)
