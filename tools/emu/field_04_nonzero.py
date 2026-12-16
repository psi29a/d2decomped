# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00401210 in game.exe 1.14d.

# gaps-runs: FUN_00401210
"""
from _leaf_rig import main


def model(c):
    """Test the dword at ECX+4 for nonzero."""
    c.c = c.p
    c.put(c.p + 4, c.v)
    return int(c.v != 0)


if __name__ == "__main__":
    main(0x00401210, 9, 0, model)
