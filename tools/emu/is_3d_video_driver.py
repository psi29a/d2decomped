# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004f6270 in game.exe 1.14d.

Thirteen bytes `33 c0 83 3d b0 8c 7c 00 04 0f 9d c0 c3` at 0x4f6270 (Disasm
0x4f6270..0x4f6290 on 2026-12-22): XOR EAX,EAX / CMP dword [0x7c8cb0],4 /
SETGE AL / RET, then three cc — the answer is one when the signed video mode
word at DAT_007c8cb0 is 4 or more, else zero. renderer_mode (FUN_004f5140,
names.tsv) returns that same word as "the driver mode 1/3/4/6". Modes 4
(Glide/3dfx) and 6 (Direct3D) are the supported 3D drivers; `-opengl` and
`-rave` only set the separate lighting word DAT_00712ccc to 5 and 7
(bugs.md:106), and modes 5 and 7 have no driver table in this build
(video-drivers.md "Picking one"). d2win-messages.md:64 names this predicate's
use: "With a 3D driver (FUN_004f6270) a point past the window size - 1 is
clamped and the OS cursor moved there (SetCursorPos)".

XrefsTo (2026-12-22): two sites — 0x468865 in FUN_00468840 and 0x4fa71b in
FUN_004fa6b0, neither with a names.tsv row; d2win-messages.md:64 covers the
mouse-move handler, client-frontier.md:100 that its cursor hiding follows.

# gaps-runs: 004f6270
"""
from _leaf_rig import main


def model(c):
    """One when DAT_0x7c8cb0 (the video mode) is 4 or more signed, else zero."""
    c.put(0x7c8cb0, c.v)
    return int(c.v >= 4 if c.v < 0x80000000 else False)


if __name__ == "__main__":
    main(0x004f6270, 13, 0, model)