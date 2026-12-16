# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004ae130 in game.exe 1.14d.

# gaps-runs: FUN_004ae130
"""
from _leaf_rig import main


def model(c):
    """Type one with nonnull link at +20, read at link plus 60 (4 bytes, fallback -1)."""
    c.c = c.p if c.i % 5 else 0
    # Include tags that look like type one after truncation.
    kind = (1, 0, 1, 2, 1, 3, 0x10001, 0xffffffff)[c.i % 8]
    link = c.q if c.i % 3 else 0
    if c.c:
        c.put(c.p, kind)
    if c.c and kind == 1:
        c.put(c.p + 20, link)
    valid = c.c and kind == 1 and link
    if valid:
        c.put(c.q + 60, c.v, 4)
    value = c.v if valid else -1
    return value


if __name__ == "__main__":
    main(0x004ae130, 24, 0, model)
