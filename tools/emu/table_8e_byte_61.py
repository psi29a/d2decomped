# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004818c0 in game.exe 1.14d.

# gaps-runs: FUN_004818c0
"""
from _leaf_rig import main


def model(c):
    """Read byte +61 at stride 142. Invalid indices use a synthetic mapped low page. Only AL replaced."""
    base = c.p if c.i % 5 else 0
    # Cross the word boundary on both sides of the signed limit.
    indices = (-1, 0, 1, 2, 3, 4, 5, -0x80000000, 0x10000, 0x10001, 0x7ffffffe)
    counts = (3, 0, -1, 1, 5, 0x10001, 0x7fffffff)
    count = counts[(c.i // len(indices)) % len(counts)]
    index = indices[c.i % len(indices)]
    c.c = index
    c.put(0x7bc9a0, base)
    if not base:
        return 0
    if index >= 0:
        c.put(0x7bc9a4, count)
    record = (base + 142 * index) & 0xffffffff if 0 <= index < count else 0
    c.put(record + 61, c.v, 1)
    return (c.p & ~255) | (c.v & 255)


if __name__ == "__main__":
    main(0x004818c0, 42, 0, model)
