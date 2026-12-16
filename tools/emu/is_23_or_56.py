# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_005c3400 in game.exe 1.14d.

# gaps-runs: FUN_005c3400
"""
from _leaf_rig import main


def model(c):
    """Accept ECX equal to 23 or 56."""
    c.c = (c.i % 60) | (0, 0x100, 0x10000, 0x80000000)[(c.i // 60) % 4]
    return int(c.c in (23, 56))


if __name__ == "__main__":
    main(0x005c3400, 20, 0, model)
