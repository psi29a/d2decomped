# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004b8580 in game.exe 1.14d.

# gaps-runs: FUN_004b8580
"""
from _leaf_rig import P, main


def model(c):
    """Return ECX+0x44 contents or minus one for null."""
    c.c = P if c.i % 2 else 0
    c.put(P + 0x44, c.v)
    return c.v if c.c else -1


if __name__ == "__main__":
    main(0x004b8580, 12, 0, model)
