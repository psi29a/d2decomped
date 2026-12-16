# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0050ef80 in game.exe 1.14d.

# gaps-runs: FUN_0050ef80
"""
from _leaf_rig import P, Q, R, main


def model(c):
    """Remove first node, repairing the back link or clearing the tail."""
    c.d = P
    size = c.i % 4
    head = Q if size else 0
    next_node = R if size >= 2 else 0
    tail = (0, Q, R, R + 64)[size]
    c.put(P + 12, head)
    c.put(P + 16, tail)
    if next_node:
        c.put(R + 16, Q)
        c.put(R + 12, tail if size == 3 else 0)
    if size == 3:
        c.put(tail + 16, R)
    if head:
        c.put(Q + 12, next_node)
        c.store(P + 12, next_node)
        c.store((next_node or P) + 16, 0)
        c.store(Q + 12, 0)
        c.store(Q + 16, 0)
    return head


if __name__ == "__main__":
    main(0x0050ef80, 46, 0, model)
