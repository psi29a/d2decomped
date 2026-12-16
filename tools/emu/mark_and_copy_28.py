# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00592f80 in game.exe 1.14d.

# gaps-runs: FUN_00592f80
"""
from _leaf_rig import P, Q, R, main


def model(c):
    """Set byte +73 and copy argument field +12 or minus one into +40."""
    c.d = P
    arg = R if c.i % 3 else 0
    c.args = (arg,)
    c.put(P + 24, Q)
    c.put(R + 12, c.v)
    c.store(Q + 73, 1, 1)
    c.store(Q + 40, c.v if arg else -1)
    return Q


if __name__ == "__main__":
    main(0x00592f80, 37, 4, model)
