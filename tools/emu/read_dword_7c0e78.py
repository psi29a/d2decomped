# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004b90f0 in game.exe 1.14d.

# gaps-runs: FUN_004b90f0
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x7c0e78."""
    c.put(0x7c0e78, c.v)
    return c.v


if __name__ == "__main__":
    main(0x004b90f0, 6, 0, model)
