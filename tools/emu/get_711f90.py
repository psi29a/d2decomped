# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00466dc0 in game.exe 1.14d.

# gaps-runs: FUN_00466dc0
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x711f90, the monster class the hit-chance hover reads."""
    c.put(0x711f90, c.v)
    return c.v


if __name__ == "__main__":
    main(0x00466dc0, 6, 0, model)