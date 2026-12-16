# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_005a0120 in game.exe 1.14d.

# gaps-runs: FUN_005a0120
"""
from _leaf_rig import main


def model(c):
    """Type one with nonnull link at +20, address at link plus 28."""
    c.c = c.p if c.i % 5 else 0
    # Include tags that look like type one after truncation.
    kind = (1, 0, 1, 2, 1, 3, 0x10001, 0xffffffff)[c.i % 8]
    link = c.q if c.i % 3 else 0
    if c.c:
        c.put(c.p, kind)
    if c.c and kind == 1:
        c.put(c.p + 20, link)
    valid = c.c and kind == 1 and link
    return c.q + 28 if valid else 0


if __name__ == "__main__":
    main(0x005a0120, 23, 0, model)
