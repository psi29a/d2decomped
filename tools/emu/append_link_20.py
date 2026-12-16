# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0050ea40 in game.exe 1.14d.

# gaps-runs: FUN_0050ea40
"""
from _leaf_rig import main


def model(c):
    """Append ECX to EAX list with node links at +20 and +24."""
    c.a, c.c = c.p, c.q
    size = c.i % 3
    head = (0, c.r, c.r + 64)[size]
    tail = c.r if size else 0
    c.put(c.p + 12, head)
    c.put(c.p + 16, tail)
    if size == 2:
        c.put(head + 20, tail)
        c.put(tail + 24, head)
    if tail:
        c.store(c.r + 20, c.q)
        c.store(c.q + 24, c.r)
    else:
        c.store(c.p + 12, c.q)
    c.store(c.p + 16, c.q)
    return c.p


if __name__ == "__main__":
    main(0x0050ea40, 29, 0, model)
