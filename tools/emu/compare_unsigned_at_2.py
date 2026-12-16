# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00527ae0 in game.exe 1.14d.

# gaps-runs: FUN_00527ae0
"""
from _leaf_rig import main


def model(c):
    """Compare unsigned fields at offset 2 by subtraction."""
    c.args = (c.p, c.q)
    left = c.v
    right = c.v if c.i % 3 == 0 else c.w
    c.put(c.p + 2, left)
    c.put(c.q + 2, right)
    return (left & 0xffff) - (right & 0xffff)


if __name__ == "__main__":
    main(0x00527ae0, 21, 0, model)
