# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00586b30 in game.exe 1.14d.

# gaps-runs: FUN_00586b30
"""
from _leaf_rig import main


def model(c):
    """Read indexed word up to index 65 unsigned else minus one."""
    indices = (-1, 0x10000, 0x10041, 0x80000001)
    c.c = indices[c.i] if c.i < len(indices) else c.i % 69 - 1
    if not 0 <= c.c <= 65:
        return -1
    c.put(0x744304, c.p)
    c.put(c.p + 0xae0 + 2 * c.c, c.v, 2)
    return c.v & 65535


if __name__ == "__main__":
    main(0x00586b30, 23, 0, model)
