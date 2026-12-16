# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004fda80 in game.exe 1.14d.

# gaps-runs: FUN_004fda80
"""
from _leaf_rig import main


def model(c):
    """Test word at ECX for exactly 255."""
    c.c = c.p
    c.put(c.p, c.v, 2)
    return int((c.v & 65535) == 255)


if __name__ == "__main__":
    main(0x004fda80, 24, 0, model)
