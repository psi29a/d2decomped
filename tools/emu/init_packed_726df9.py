# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004b6410 in game.exe 1.14d.

# gaps-runs: FUN_004b6410
"""
from _leaf_rig import main


def model(c):
    """Write two unaligned dwords and a word then return one."""
    c.store(0x726df9, 3)
    c.store(0x726e0b, 0x4b5c60)
    c.store(0x726dff, 0xd45, 2)
    return 1


if __name__ == "__main__":
    main(0x004b6410, 35, 0, model)
