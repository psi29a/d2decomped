# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00468040 in game.exe 1.14d.

# gaps-runs: FUN_00468040
"""
from _leaf_rig import main


def model(c):
    """Publish ECX with mode seven for zero EDX or eight otherwise."""
    c.d = c.v
    mode = 7 + int(bool(c.d))
    c.store(0x7a6abc, 0)
    c.store(0x7a6adc, 6)
    c.store(0x7a6ae0, c.c)
    c.store(0x7a6af0, mode)
    return mode


if __name__ == "__main__":
    main(0x00468040, 42, 0, model)
