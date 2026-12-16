# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0053fae0 in game.exe 1.14d.

# gaps-runs: FUN_0053fae0
"""
from _leaf_rig import main


def model(c):
    """Clear mask 0x400 at linked field +8 when link exists."""
    c.c = c.p
    link = c.q if c.i % 3 else 0
    c.put(c.p + 0x1d28, link)
    if link:
        c.put(c.q + 8, c.v)
        c.store(c.q + 8, c.v & ~0x400)
    return link


if __name__ == "__main__":
    main(0x0053fae0, 18, 0, model)
