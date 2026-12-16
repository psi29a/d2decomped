# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_005093f0 in game.exe 1.14d.

# gaps-runs: FUN_005093f0
"""
from _leaf_rig import main


def model(c):
    """Shift the indexed dword left eight places."""
    # Synthetic slots include an offset that wraps back to the first slot.
    edges = (0x10000, 0x10001, 0x40000000, 0xffffffff)
    c.c = edges[c.i] if c.i < len(edges) else c.i % 7
    c.put((0x87eba0 + 4 * c.c) & 0xffffffff, c.v)
    return c.v << 8


if __name__ == "__main__":
    main(0x005093f0, 11, 0, model)
