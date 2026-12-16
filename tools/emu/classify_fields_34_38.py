# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004bbf90 in game.exe 1.14d.

# gaps-runs: FUN_004bbf90
"""
from _leaf_rig import main


def model(c):
    """Return one for nonzero +0x34 else twice the truth of +0x38."""
    first = (0, 1, 2, 0x80000000)[c.i % 4]
    second = (0, 1, 2, 0x10000, 0x80000000)[(c.i // 4) % 5]
    c.c = c.p
    c.put(c.p + 52, first)
    if first:
        return 1
    c.put(c.p + 56, second)
    return 2 * bool(second)


if __name__ == "__main__":
    main(0x004bbf90, 23, 0, model)
