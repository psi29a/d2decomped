# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0044da30 in game.exe 1.14d.

# gaps-runs: 0044da30
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x7a0620, the leave flag (net-join.md:1195)."""
    c.put(0x7a0620, c.v)
    return c.v


if __name__ == "__main__":
    main(0x0044da30, 6, 0, model)