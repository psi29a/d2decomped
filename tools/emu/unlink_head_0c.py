# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0050ef80 in game.exe 1.14d.

# gaps-runs: FUN_0050ef80
"""
from _leaf_rig import P, Q, R, main


def model(c):
    """Remove first node, repairing the back link or clearing the tail."""
    c.d = P
    head = Q if c.i % 3 else 0
    next_node = R if c.i % 3 == 2 else 0
    c.put(P + 12, head)
    c.put(P + 16, next_node or head)
    if head:
        c.put(Q + 12, next_node)
        c.store(P + 12, next_node)
        c.store((next_node or P) + 16, 0)
        c.store(Q + 12, 0)
        c.store(Q + 16, 0)
    return head


if __name__ == "__main__":
    main(0x0050ef80, 46, 0, model)
