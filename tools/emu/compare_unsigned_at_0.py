# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00402c10 in game.exe 1.14d.

# gaps-runs: FUN_00402c10
"""
from _leaf_rig import P, Q, main


def model(c):
    """Compare unsigned fields at offset 0 returning minus one, zero or one."""
    c.args = (P, Q)
    left = c.v
    right = c.v if c.i % 3 == 0 else c.w
    c.put(P + 0, left)
    c.put(Q + 0, right)
    return (left > right) - (left < right)


if __name__ == "__main__":
    main(0x00402c10, 28, 0, model)
