# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00638cc0 in game.exe 1.14d.

# gaps-runs: FUN_00638cc0
"""
from _leaf_rig import main


def model(c):
    """Return fixed address 0x96cab0."""
    return 0x96cab0


if __name__ == "__main__":
    main(0x00638cc0, 6, 0, model)
