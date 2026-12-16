# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0063e7e0 in game.exe 1.14d.

# gaps-runs: FUN_0063e7e0
"""
from _leaf_rig import P, Q, main


def model(c):
    """Sign extend two indexed bytes into separate output dwords."""
    idx = c.i % 256
    c.args = ((c.v & 0xffffff00) | idx, P, Q)
    x = c.v & 255
    y = c.w & 255
    c.put(0x6ea998 + idx, x, 1)
    c.put(0x6ea978 + idx, y, 1)
    c.store(P, x if x < 128 else x - 256)
    result = y if y < 128 else y - 256
    c.store(Q, result)
    return result


if __name__ == "__main__":
    main(0x0063e7e0, 35, 12, model)
