# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0066a260 in game.exe 1.14d.

# gaps-runs: FUN_0066a260
"""
from _leaf_rig import main


def model(c):
    """Give back the incoming EAX unchanged (one bare RET, no register touched)."""
    return c.a


if __name__ == "__main__":
    main(0x0066a260, 1, 0, model)