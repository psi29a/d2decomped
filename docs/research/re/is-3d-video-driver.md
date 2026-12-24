# The 3D-driver predicate, `FUN_004f6270`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x4f6270 0x4f6290` and `XrefsTo 0x4f6270` on 2026-12-22. The
oracle is `tools/emu/is_3d_video_driver.py`, a `_leaf_rig` run over the thirteen
code bytes with one seeded input word:

```sh
cd tools/emu && .venv/bin/python is_3d_video_driver.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004f6270` | `is_3d_video_driver` | Thirteen bytes: zeroes EAX, compares the signed word at 0x7c8cb0 (the video mode) with 4 and sets AL when it is 4 or more — a 0/1 answer (modes 4 and 6 are the supported 3D drivers, while 5 and 7 have no driver table), else zero; then three `cc` | no counterpart: d2d draws the hand itself and picks its path from its own configuration (not compared) |

## The thirteen bytes

```
XOR EAX,EAX                    ; 33 c0
CMP dword ptr [0x007c8cb0],4   ; 83 3d b0 8c 7c 00 04
SETGE AL                       ; 0f 9d c0
RET                            ; c3
```

then three `cc` up to 0x4f6280 where the next function starts. No register but
EAX is written and no stack word is read: the whole function is a signed
`[DAT_007c8cb0] >= 4` as a 0/1 answer. renderer_mode (`FUN_004f5140`, names.tsv)
returns that same word, "the driver mode 1/3/4/6" (video-drivers.md); bugs.md:106
records the two copies of the mode: the driver pick reads only `-3dfx` (4),
`-w` (1) and `-d3d` (6), else DirectDraw (3), into `DAT_007c8cb0`, while
`-opengl` and `-rave` only set the separate lighting word `DAT_00712ccc` to 5
and 7. Modes 4 (Glide/3dfx) and 6 (Direct3D) are the supported 3D drivers;
modes 5 and 7 have no driver table in this build (video-drivers.md "Picking
one"). d2win-messages.md:64 names this predicate's job: "With a 3D driver
(`FUN_004f6270`) a point past the window size − 1 is clamped and the OS cursor
moved there (`SetCursorPos`)"; client-frontier.md's `os_cursor_hide` note
hides its Windows cursor on the complement set "4, 5 or 6", without mode 7.

## Callers

XrefsTo on 2026-12-22 lists two sites, neither caller carrying a names.tsv row:
0x468865 in `FUN_00468840` and 0x4fa71b in `FUN_004fa6b0`. d2win-messages.md:64
covers the mouse-move handler (message 0 / 0x200, whose path this predicate
gates), and client-frontier.md:100 says that handler calls the cursor hiding
after "the 3D driver's window clamp".

## The oracle

The `_leaf_rig` run seeds the one input word at 0x7c8cb0 and expects the model's
answer (one from 4 up, zero below) with EAX as the only changed register, no
stores and a plain `RET`. The fixed edges put the word at 0, 1, the unsigned max,
2 — just below the threshold — the sign edge and small values, so a stuck-one or
an unsigned comparison differing on negatives differ. Both required mutations
('flip result bit', 'wrong stack cleanup') are caught at the default count and
at `--count 1` (2026-12-22).