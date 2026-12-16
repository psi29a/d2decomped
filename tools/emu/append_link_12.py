# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0050ef40 in game.exe 1.14d.

# gaps-runs: FUN_0050ef40
"""
from _leaf_rig import main


def model(c):
    """Append ECX to EAX list with node links at +12 and +16."""
    c.a, c.c = c.p, c.q
    # Include a stale tail on an empty list to isolate the head test.
    head = (0, c.r, c.r + 64, 0)[c.i % 4]
    tail = 0 if c.i % 4 == 0 else c.r
    c.put(c.p + 12, head)
    c.put(c.p + 16, tail, readable=bool(head))
    if head and head != tail:
        c.put(head + 12, tail, readable=False)
        c.put(tail + 16, head, readable=False)
    if head:
        c.store(tail + 12, c.q)
        c.store(c.q + 16, tail)
    else:
        c.store(c.p + 12, c.q)
    c.store(c.p + 16, c.q)
    return c.p


if __name__ == "__main__":
    main(0x0050ef40, 29, 0, model)
