# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00661230 in game.exe 1.14d.

# gaps-runs: FUN_00661230
"""
from _leaf_rig import main


def model(c):
    """Copy low byte of second argument to first plus eight."""
    c.args = (c.p, c.v)
    c.arg_widths = (4, 1)
    c.store(c.p + 8, c.v, 1)
    return (c.a & ~255) | (c.v & 255)


if __name__ == "__main__":
    main(0x00661230, 16, 8, model)
