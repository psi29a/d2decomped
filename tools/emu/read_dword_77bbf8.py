# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0043db10 in game.exe 1.14d.

# gaps-runs: FUN_0043db10
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x77bbf8."""
    c.put(0x77bbf8, c.v)
    return c.v


if __name__ == "__main__":
    main(0x0043db10, 6, 0, model)
