# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0044c930 in game.exe 1.14d.

# gaps-runs: FUN_0044c930
"""
from _leaf_rig import main


def model(c):
    """Publish ECX and its indexed dword from 0x70ef0c."""
    # Synthetic slots include an offset that wraps back to the first slot.
    edges = (0x10000, 0x10001, 0x40000000, 0xffffffff)
    c.c = edges[c.i] if c.i < len(edges) else c.i % 8
    c.put((0x70ef0c + 4 * c.c) & 0xffffffff, c.v)
    c.store(0x7a0480, c.c)
    c.store(0x7a0484, c.v)
    return c.v


if __name__ == "__main__":
    main(0x0044c930, 19, 0, model)
