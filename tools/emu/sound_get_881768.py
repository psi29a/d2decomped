# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00513b50 in game.exe 1.14d.

# gaps-runs: FUN_00513b50
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x881768, the DirectSound manager object sound_init creates."""
    c.put(0x881768, c.v)
    return c.v


if __name__ == "__main__":
    main(0x00513b50, 6, 0, model)