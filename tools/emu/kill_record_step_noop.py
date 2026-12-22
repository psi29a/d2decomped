# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0066a220 in game.exe 1.14d.

# gaps-runs: FUN_0066a220
"""
from _leaf_rig import main


def model(c):
    """Discard the two stack words and return (a bare RET 8); EAX passes through."""
    return c.a


if __name__ == "__main__":
    main(0x0066a220, 3, 8, model)