# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0050ef40 in game.exe 1.14d.

# gaps-runs: FUN_0050ef40
"""
from _leaf_rig import P, Q, R, main


def model(c):
    """Append ECX to EAX list with node links at +12 and +16."""
    c.a, c.c = P, Q
    old = R if c.i % 2 else 0
    c.put(P + 12, old)
    c.put(P + 16, old)
    if old:
        c.store(R + 12, Q)
        c.store(Q + 16, R)
    else:
        c.store(P + 12, Q)
    c.store(P + 16, Q)
    return P


if __name__ == "__main__":
    main(0x0050ef40, 29, 0, model)
