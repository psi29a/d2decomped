# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00638ac0 in game.exe 1.14d.

# gaps-runs: FUN_00638ac0
"""
from _leaf_rig import main


def model(c):
    """Compare unsigned fields at offset 4 returning minus one, zero or one."""
    c.args = (c.p, c.q)
    left = c.v
    right = c.v if c.i % 3 == 0 else c.w
    c.put(c.p + 4, left)
    c.put(c.q + 4, right)
    return (left > right) - (left < right)


if __name__ == "__main__":
    main(0x00638ac0, 30, 0, model)
