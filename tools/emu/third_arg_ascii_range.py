# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004435d0 in game.exe 1.14d.

# gaps-runs: FUN_004435d0
"""
from _leaf_rig import main


def model(c):
    """Accept first byte of argument three from 32 through 127 inclusive."""
    c.args = (c.v, c.w, c.p)
    c.arg_widths = (0, 0, 4)
    # The first signed comparison rejects negative bytes. After sign
    # extension the later >= 128 branch is therefore unreachable.
    b = (c.i + 97) % 256
    c.put(c.p, b, 1)
    return int(32 <= b < 128)


if __name__ == "__main__":
    main(0x004435d0, 38, 12, model)
