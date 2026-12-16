# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00659e30 in game.exe 1.14d.

# gaps-runs: FUN_00659e30
"""
from _leaf_rig import Q, main


def model(c):
    """Return base plus twelve times signed in-range argument else zero."""
    idx = c.i % 6 - 1
    c.args = (idx,)
    c.put(0x96c7b8, 3)
    c.put(0x96c7b4, Q)
    return Q + 12 * idx if 0 <= idx < 3 else 0


if __name__ == "__main__":
    main(0x00659e30, 40, 4, model)
