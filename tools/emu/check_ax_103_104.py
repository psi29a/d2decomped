# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00469420 in game.exe 1.14d.

# gaps-runs: FUN_00469420
"""
from _leaf_rig import main


def model(c):
    """Accept AX 0x103 or 0x104 with a nonzero table entry and optionally write 0xf8a."""
    ax = (0x102, 0x103, 0x104, 0x105, 3, 4, 0x203, 0x204)[c.i % 8]
    c.a = (c.v & 0xffff0000) | ax
    c.c = c.i % 7
    c.d = c.q if c.i % 3 else 0
    entry = (0, 0x10000, c.w)[(c.i // 8) % 3]
    if ax not in (0x103, 0x104):
        return 1
    c.put(0x71269c + c.c * 12, entry)
    if not entry:
        return 1
    if c.d:
        c.store(c.q, 0xf8a, 2)
    return 0


if __name__ == "__main__":
    main(0x00469420, 44, 0, model)
