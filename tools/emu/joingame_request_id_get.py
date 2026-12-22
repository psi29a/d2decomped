# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00449bd0 in game.exe 1.14d.

# gaps-runs: FUN_00449bd0
"""
from _leaf_rig import main


def model(c):
    """Return the word at 0x798f80, the last 0x04 reply's request id; MOV AX keeps
    the incoming EAX upper half."""
    c.put(0x798f80, c.v, 2)
    return (c.a & 0xffff0000) | (c.v & 0xffff)


if __name__ == "__main__":
    main(0x00449bd0, 7, 0, model)