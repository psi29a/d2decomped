# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0050ef80 in game.exe 1.14d.

# gaps-runs: FUN_0050ef80
"""
from _leaf_rig import main


def model(c):
    """Remove first node, repairing the back link or clearing the tail."""
    c.d = c.p
    size = c.i % 4
    head = c.q if size else 0
    next_node = c.r if size >= 2 else 0
    tail = (0, c.q, c.r, c.r + 64)[size]
    c.put(c.p + 12, head)
    # An empty head wins even if the tail has not been cleared.
    if not head and c.i % 8 == 4:
        tail = c.r
    c.put(c.p + 16, tail, readable=False)
    if next_node:
        c.put(c.r + 16, c.q, readable=False)
        c.put(c.r + 12, tail if size == 3 else 0, readable=False)
    if size == 3:
        c.put(tail + 16, c.r, readable=False)
    if head:
        c.put(c.q + 12, next_node)
        c.store(c.p + 12, next_node)
        c.store((next_node or c.p) + 16, 0)
        c.store(c.q + 12, 0)
        c.store(c.q + 16, 0)
    return head


if __name__ == "__main__":
    main(0x0050ef80, 46, 0, model)
