# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0044d540 in game.exe 1.14d.

# gaps-runs: FUN_0044d540
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x7a05f4."""
    c.put(0x7a05f4, c.v)
    return c.v


if __name__ == "__main__":
    main(0x0044d540, 6, 0, model)
