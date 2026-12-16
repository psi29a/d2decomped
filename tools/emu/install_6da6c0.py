# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004be080 in game.exe 1.14d.

# gaps-runs: FUN_004be080
"""
from _leaf_rig import main


def model(c):
    """Set the first dword at ECX to 0x6da6c0."""
    c.c = c.p
    c.store(c.p, 0x6da6c0)
    return c.a


if __name__ == "__main__":
    main(0x004be080, 7, 0, model)
