# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0040abe0 in game.exe 1.14d.

# gaps-runs: 0040abe0
"""
from _leaf_rig import main


def model(c):
    """Hand back 0 whatever the registers hold (XOR EAX,EAX then a bare RET)."""
    return 0


if __name__ == "__main__":
    main(0x0040abe0, 3, 0, model)