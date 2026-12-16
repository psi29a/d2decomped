# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00487b70 in game.exe 1.14d.

# gaps-runs: FUN_00487b70
"""
from _leaf_rig import main


def model(c):
    """Store 1 at 0x7bcc0c."""
    c.store(0x7bcc0c, 1)
    return c.a


if __name__ == "__main__":
    main(0x00487b70, 11, 0, model)
