# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00600d30 in game.exe 1.14d.

# gaps-runs: FUN_00600d30
"""
from _leaf_rig import main


def model(c):
    """Accept only arguments eight and sixteen."""
    c.args = (4 * (c.i % 4), c.i % 19)
    return int(c.args == (8, 16))


if __name__ == "__main__":
    main(0x00600d30, 37, 8, model)
