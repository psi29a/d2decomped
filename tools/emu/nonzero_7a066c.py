# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0044bfe0 in game.exe 1.14d.

# gaps-runs: FUN_0044bfe0
"""
from _leaf_rig import main


def model(c):
    """Test dword 0x7a066c for nonzero."""
    c.put(0x7a066c, c.v)
    return int(bool(c.v))


if __name__ == "__main__":
    main(0x0044bfe0, 12, 0, model)
