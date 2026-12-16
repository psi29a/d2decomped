# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004bc160 in game.exe 1.14d.

# gaps-runs: FUN_004bc160
"""
from _leaf_rig import P, main


def model(c):
    """Clear active state and consume the first one at +0x34 or +0x38."""
    c.c = P
    c.args = (c.w,)
    active = c.i % 3
    first = (0, 1, 2, 0xffffffff)[c.i % 4]
    second = c.i % 5
    c.put(P + 48, active)
    c.put(P + 52, first)
    c.put(P + 56, second)
    if not active:
        return 0
    c.store(P + 64, 0)
    c.store(P + 48, 0)
    if first == 1:
        c.store(P + 52, 0)
    elif second == 1:
        c.store(P + 56, 0)
    else:
        return 0
    return 1


if __name__ == "__main__":
    main(0x004bc160, 45, 4, model)
