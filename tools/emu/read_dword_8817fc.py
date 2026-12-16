# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00515060 in game.exe 1.14d.

# gaps-runs: FUN_00515060
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x8817fc."""
    c.put(0x8817fc, c.v)
    return c.v


if __name__ == "__main__":
    main(0x00515060, 6, 0, model)
