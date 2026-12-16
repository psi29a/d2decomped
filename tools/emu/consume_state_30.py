# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004bc160 in game.exe 1.14d.

# gaps-runs: FUN_004bc160
"""
from _leaf_rig import main


def model(c):
    """Clear active state and consume the first one at +0x34 or +0x38."""
    c.c = c.p
    c.args = (c.w,)
    c.arg_widths = (0,)
    active = (0, 1, 2, 0x10000)[c.i % 4]
    tags = (0, 1, 2, 0xffffffff, 0x10001)
    first = tags[(c.i // 4) % len(tags)]
    second = tags[(c.i // 20) % len(tags)]
    c.put(c.p + 48, active)
    if not active:
        return 0
    c.put(c.p + 52, first)
    c.store(c.p + 64, 0)
    c.store(c.p + 48, 0)
    if first == 1:
        c.store(c.p + 52, 0)
    else:
        c.put(c.p + 56, second)
        if second != 1:
            return 0
        c.store(c.p + 56, 0)
    return 1


if __name__ == "__main__":
    main(0x004bc160, 45, 4, model)
