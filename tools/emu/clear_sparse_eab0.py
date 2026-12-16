# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004dcf10 in game.exe 1.14d.

# gaps-runs: FUN_004dcf10
"""
from _leaf_rig import main


def model(c):
    """Clear four dwords relative to ECX and return zero."""
    c.c = c.p
    for offset in (0xeab0, 0xea9c, 0x38, 0xeaa8):
        c.store(c.p + offset, 0)
    return 0


if __name__ == "__main__":
    main(0x004dcf10, 24, 0, model)
