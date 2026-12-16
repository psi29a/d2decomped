# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00513bb0 in game.exe 1.14d.

# gaps-runs: FUN_00513bb0
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x72f830."""
    c.put(0x72f830, c.v)
    return c.v


if __name__ == "__main__":
    main(0x00513bb0, 6, 0, model)
