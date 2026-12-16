# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0052daf0 in game.exe 1.14d.

# gaps-runs: FUN_0052daf0
"""
from _leaf_rig import main


def model(c):
    """Return one without stack arguments consumed."""
    return 1


if __name__ == "__main__":
    main(0x0052daf0, 6, 0, model)
