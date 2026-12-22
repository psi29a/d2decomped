# skilltree-panel-draw

The 'T' panel backdrop, `FUN_004aaae0`, traced against game.exe 1.14d and modeled by an
oracle that runs the real bytes.

| Address | Name | Notes | Counterpart |
| --- | --- | --- | --- |
| `FUN_004aaae0` | `skilltree_panel_draw` | ECX-free, two stack words: stores `a1` at `ebp-0x14` (dead) and uses `a2` as the open tab; draws frames 0..3 then `4t..4t+3` at four corners via the frame-draw slot `FUN_004f6480` | no counterpart found in the tree; d2d owns its UI code |

## Evidence

`objdump -d -M intel` over `0x4aaae0..0x4aacd1` on 2026-12-15. The body is straight
line: one memset of a 0x48 buffer through the thunk `FUN_00681ef0`, then eight calls
of `FUN_004f6480` (the frame draw, stdcall with six stack words the callee pops), and
the tail `POP ESI; MOV ESP,EBP; POP EBP; RET 8`. The eight return sites are 0x4aab40,
0x4aab7a, 0x4aabb1, 0x4aabe7, 0x4aac27, 0x4aac60, 0x4aac99 and 0x4aaccd.

The frame index each draw reads comes from the buffer's first dword: `i` for the first
four calls, `[a2]*4 + (i-4)` for the last four — so the base panel is drawn at frames
0..3 and the open tab at frames `4t..4t+3`, matching skill-tree.md's description of
the `skltree_<class>_back` art. The two coordinate words come from globals: x =
[0x71146c] - [0x7a2858] minus an offset that runs -0x140 and -0x40, y = [0x7a285c] +
[0x711470] minus an offset that runs -0xe0 and -0x30, alternating across the four
corners.

## What it does

The buffer doubles as the argument block: each draw takes `&buffer` as its first word,
so the frame index is written into buffer dword 0 right before each call. Dead writes
the trace pins: `a1` lands at buffer dword 13 (`ebp-0x14`, with no later read) and
one zero write sits at buffer dword 16 (`ebp-0x8`).

## What belongs to it

The panel family is documented in skill-tree.md: the back art loader `FUN_004aa920`,
the label pass `FUN_004aace0` and the tab strip `FUN_004ab7e0`. The frame-draw slot
`FUN_004f6480` forwards to driver table slot +0x84 (frame_pair_draw.md covers its
other callers). The memset thunk `FUN_00681ef0` is the plain-RET CRT entry names.tsv
documents elsewhere.

## Oracle

    cd tools/emu && .venv/bin/python skilltree_panel_draw.py --exe /path/to/game.exe --count 300
    cd tools/emu && .venv/bin/python skilltree_panel_draw.py --exe /path/to/game.exe --mutation-check

The oracle runs `FUN_004aaae0` on real bytes with the memset and the draw stubbed,
plants the four coordinate globals per case, refills a sentinel stack window under the
entry ESP and compares that window, the call log with its frame indices, the registers
and the final ESP against a model transcribed from the disassembly.
