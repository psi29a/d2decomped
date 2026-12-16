# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00600d30 in game.exe 1.14d.

# gaps-runs: FUN_00600d30
"""
from _leaf_rig import main


def model(c):
    """Accept only arguments eight and sixteen."""
    first = (0, 4, 8, 12, 0x108, 0x10008, 0x10004)
    second = (0, 15, 16, 17, 0x110, 0x10010)
    c.args = (first[c.i % len(first)], second[(c.i // len(first)) % len(second)])
    c.arg_widths = (4, 4 if c.args[0] == 8 else 0)
    return int(c.args == (8, 16))


if __name__ == "__main__":
    main(0x00600d30, 37, 8, model)
