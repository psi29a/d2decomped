# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_005991b0 in game.exe 1.14d.

# gaps-runs: FUN_005991b0
"""
from _leaf_rig import main


def model(c):
    """Discard the one stack word and return (a bare RET 4); EAX passes through."""
    return c.a


if __name__ == "__main__":
    main(0x005991b0, 3, 4, model)