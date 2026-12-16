# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004e6c50 in game.exe 1.14d.

# gaps-runs: FUN_004e6c50
"""
from _leaf_rig import main


def model(c):
    """Return index if nonnegative and below count at +0xa80 else minus one."""
    count = (3, 0, -1, 1, 5, 0x7fffffff)[(c.i // 8) % 6]
    index = (-1, 0, 1, 2, 3, 4, 5, -0x80000000)[c.i % 8]
    c.c = index
    c.put(0x744304, c.p)
    c.put(c.p + 0xa80, count)
    return index if 0 <= index < count else -1


if __name__ == "__main__":
    main(0x004e6c50, 24, 0, model)
