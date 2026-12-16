# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00468010 in game.exe 1.14d.

# gaps-runs: FUN_00468010
"""
from _leaf_rig import main


def model(c):
    """Publish ECX and EDX with both mode fields set to six."""
    c.store(0x7a6abc, c.c)
    c.store(0x7a6adc, 6)
    c.store(0x7a6ae0, c.d)
    c.store(0x7a6af0, 6)
    return 6


if __name__ == "__main__":
    main(0x00468010, 28, 0, model)
