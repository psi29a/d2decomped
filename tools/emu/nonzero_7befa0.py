# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004979e0 in game.exe 1.14d.

# gaps-runs: FUN_004979e0
"""
from _leaf_rig import main


def model(c):
    """Test dword 0x7befa0 for nonzero."""
    c.put(0x7befa0, c.v)
    return int(bool(c.v))


if __name__ == "__main__":
    main(0x004979e0, 12, 0, model)
