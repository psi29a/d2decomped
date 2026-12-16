# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00555c90 in game.exe 1.14d.

# gaps-runs: FUN_00555c90
"""
from _leaf_rig import P, Q, main


def model(c):
    """Return base plus 228 times signed in-range index else zero."""
    count = (3, 0, -1, 1, 5, 0x7fffffff)[(c.i // 8) % 6]
    index = (-1, 0, 1, 2, 3, 4, 5, -0x80000000)[c.i % 8]
    c.c = index
    c.put(0x744304, P)
    c.put(P + 0xbfc, count)
    c.put(P + 0xbf8, Q)
    return Q + index * 228 if 0 <= index < count else 0


if __name__ == "__main__":
    main(0x00555c90, 36, 0, model)
