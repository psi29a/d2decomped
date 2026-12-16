# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0050dbc0 in game.exe 1.14d.

# gaps-runs: FUN_0050dbc0
"""
from _leaf_rig import main


def model(c):
    """Store DL, stack byte and CL in consecutive bytes."""
    c.args = (c.v,)
    c.arg_widths = (1,)
    c.store(0x880b5a, c.c, 1)
    c.store(0x880b58, c.d, 1)
    c.store(0x880b59, c.v, 1)
    return (c.a & ~255) | (c.v & 255)


if __name__ == "__main__":
    main(0x0050dbc0, 27, 4, model)
