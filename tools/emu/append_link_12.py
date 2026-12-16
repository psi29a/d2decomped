# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0050ef40 in game.exe 1.14d.

# gaps-runs: FUN_0050ef40
"""
from _leaf_rig import P, Q, R, main


def model(c):
    """Append ECX to EAX list with node links at +12 and +16."""
    c.a, c.c = P, Q
    size = c.i % 3
    head = (0, R, R + 64)[size]
    tail = R if size else 0
    c.put(P + 12, head)
    c.put(P + 16, tail)
    if size == 2:
        c.put(head + 12, tail)
        c.put(tail + 16, head)
    if tail:
        c.store(R + 12, Q)
        c.store(Q + 16, R)
    else:
        c.store(P + 12, Q)
    c.store(P + 16, Q)
    return P


if __name__ == "__main__":
    main(0x0050ef40, 29, 0, model)
