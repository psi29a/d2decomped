# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004ac7c0 in game.exe 1.14d.

# gaps-runs: FUN_004ac7c0
"""
from _leaf_rig import P, Q, main


def model(c):
    """Type one with nonnull link at +20, read at link plus 38 (2 bytes, fallback 0)."""
    c.c = P if c.i % 5 else 0
    kind = 1 if c.i % 4 else 2
    link = Q if c.i % 3 else 0
    c.put(P, kind)
    c.put(P + 20, link)
    valid = c.c and kind == 1 and link
    c.put(Q + 38, c.v, 2)
    value = c.v if valid else 0
    return (c.a & 0xffff0000) | (value & 0xffff)


if __name__ == "__main__":
    main(0x004ac7c0, 25, 0, model)
