# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004bad70 in game.exe 1.14d.

# gaps-runs: FUN_004bad70
"""
from _leaf_rig import main


def model(c):
    """Clear EAX and discard one argument."""
    c.args = (c.v,)
    c.arg_widths = (0,)
    return 0


if __name__ == "__main__":
    main(0x004bad70, 5, 4, model)
