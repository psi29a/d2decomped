# Small UI frontier functions

These functions split into text-overlay teardown, quest-log resource
handling, and the controls/key-bindings mouse dispatcher.  The callers and
global clusters establish those subsystems; the stock-code oracle is
`tools/emu/ui_small_frontier.py --mutation-check`.

| Address | Subsystem and behaviour |
|---|---|
| `FUN_004a08c0` | Text/dialog close dispatcher (`UI/text.cpp`, no arguments, `RET 0`; verified by `tools/emu/ui_text_close.py --mutation-check`). Always sets dword `0x7bf1bc = 1`. When speech `0x7bf20a != 0` or text flag `0x7bf1c0 == 1`, takes the speech/text branch: if callback `0x7bf258` is non-null, calls `FUN_0049f960()`, `FUN_00453ae0()`, and `(*0x7bf258)(ecx=0x7bf25c, edx=1, stack0=0x7bf23f)` (`RET 4`), returning 1 and clearing only `0x7bf23f` if the callback returns non-zero (otherwise calling `FUN_004b3d10(ecx=0x7bf202)` when `0x7bf20a != 0`); with no callback, calls `FUN_004b3d10(ecx=0x7bf202)` if `0x7bf20a != 0` else `FUN_0049f960()`, then `FUN_00453ae0()`; the common tail clears `0x7bf20a`, and when `0x7bf27c == 1` clears it and calls `FUN_00451e10(ecx=FUN_004f59a0(), edx=0x722600, stack0=7)` (`RET 4`), then clears `0x7bf23f` and returns 1. Otherwise (`0x7bf20a == 0` and `0x7bf1c0 != 1`), if `0x7bf1c4 != 1` or `0x7bf1c8 == 1`, clears `0x7bf23f` and returns 0; else asserts `0x7bf1a8` non-null (line `0x947`), calls `FUN_0049d410(0x7bf1a8)` (`RET 4`) and `FUN_0040b3c0(ecx=0x7bf1a8, edx=0x6da13c, 0x949, 0)` (`RET 8`), zeroes `0x7bf1a8`, `0x7bf1c4`, `0x7bf1c8`, `0x7bf23f`, and returns 1. |
| `FUN_004a1730` | Text overlay: calls `FUN_0049f960`, clears dword `0x7bf1fa`, and, when `0x7bf250` is non-null, frees that text node with `FUN_006612a0` and clears it.  `FUN_004b3c20` calls it during the in-game overlay close. |
| `FUN_004a1760` | A five-byte tail jump to `FUN_004a08c0`, the text/dialog close dispatcher (verified through `FUN_004a08c0` by `tools/emu/ui_text_close.py --mutation-check`). |
| `FUN_004a2550` | Quest log: releases and clears DC6 handles `0x7bf2d5`, `d9`, `34d`, `d1`, `dd`, `351`, then every dword in the half-open array `0x7bf2e1..0x7bf34d`. |
| `FUN_004a2600` | A five-byte tail jump to `FUN_004a2550`; the global UI shutdown caller uses this entry. |
| `FUN_004a26b0` | Quest-log close: if state `0x7bf298` is 2, clears it plus bytes `0x7bf2b0` and `0x7bf2b3`; releases the resources above; calls `FUN_00455f20` with ECX 15, EDX 1 and its stack argument; returns 1 and pops that word. |
| `FUN_004a2840` | Quest-log key close: stdcall message record (`RET 4`) in the quest log's input table `0x70f8d8`, rows 4..6 (kind 3, key 0x1b; `panel_keys_rebind` `FUN_00453640` gives rows 5 and 6 the Clear Screen keys, record `0x6d618c`). The record gets `+0x18` = 1, `+0x1c` = 0 and goes to `FUN_00420290`; then as `FUN_004a26b0` (state 2 cleared, the resources released) with `FUN_00455f20` ECX 0xf, EDX 1 and the stack word 1, and `0x7c0259` = `GetTickCount()`. No call; three pointers in that table (`0x70f910`, `0x70f91c`, `0x70f928`). Read from the disassembly; not run by the oracle. d2d: Esc and Clear Screen close the quest log through `ClientSession::clear_screen` (session/controls.cpp), not compared. |
| `FUN_004a3120` | Critter spawn flag: with no arguments, returns 1 in AL only when the byte `0x7c0260` is nonzero and `unit_find_table_b` (`FUN_004639b0`, id `0x7c0261`, type 1) finds a record; otherwise 0. The spawner `FUN_004a3150` sets that flag after each critter; only call site `FUN_004bde40` at 0x4bde50. |
| `FUN_004a3150` | Critter spawner: entry registers ECX and EDX; with the byte `0x7c025f` clear nothing happens. Otherwise it replaces the client player's words `+0x20/+0x24` with `u32*w0*0x6ac690c5+w1` (the add's carry joining the high word), then runs 2..4 iterations (remainder r of `lo - 3q`, `q = ((lo*0xaaaaaaab)>>32)>>1`, n = r+2) calling `critter_make` per `i` with type bit `i&1`: ECX stays the constant 0x95, EDX is entry-ECX + t and the stack holds entry-EDX + t then 1. Each iteration stores -1 or `[result+0xc]` into `0x7c0261` and sets `0x7c0260` to 1. Callers `FUN_004bde40` at 0x4bdea8, 0x4bdeb8, 0x4bdecc (call and pointer scan, 2026-12-04). |
| `FUN_004a47c0` | Controls: with x in ESI and y in EDX, walks three 0x1a-byte button records at `0x7246e2`.  Each rectangle has inclusive x0/x1/y0/y1.  Returns button 0..2, or 3 when none contains the point. |
| `FUN_004a47f0` | Controls list hit test: x in EDI, y in EBX.  Inclusive list bounds are `left+0x12 .. left+(column+6)*3` and `top+0x28 .. top+0x136`, with `left=(screen_width-0x26c)/2`, `top=(screen_height-0x1a4)/2`, `column=(screen_width-2*left-0x31)/3`. |
| `FUN_004a4860` | Controls scrollbar up arrow: x in ESI is in the inclusive 14-pixel bar, y in EDI is `top+0x23 .. top+0x2f`. |
| `FUN_004a48b0` | Controls scrollbar down arrow: the same x range, y `top+0x125 .. top+0x131`, inclusive. |
| `FUN_004a4900` | Controls page-above region: same x range, `top+0x2f < y < 0x7c02cc` (thumb top). |
| `FUN_004a4950` | Controls thumb: same x range, `thumb_top <= y <= thumb_top + 12 * 0x7c0278`; the latter global is the thumb row count. |
| `FUN_004a49a0` | Controls page-below region: same x range, `thumb_top + 12 * thumb_rows < y < top+0x125`. |
| `FUN_004a4a10` | Controls release match: EAX is y and ECX is x.  It requires the point in the list (`FUN_004a47f0`), the row from `FUN_004a4720` to equal selected row `0x7c02b0`, and the computed column side (`x < left+0x12+2*column`) to equal `0x7246d4`; returns 1 only then. |

`ControlsUI::mouse_frame` implements all eight controls predicates and the
press/release state machine.  `quest_log_close` implements the quest close
state, but d2d owns decoded sprites rather than the stock DC6 handles, so the
three release entry points have no separate d2d function.  The stock text-node
allocator likewise has no direct d2d counterpart.

## Remaining gaps

The entry points in the table above (including `FUN_004a08c0` and `FUN_004a1760`,
verified by `tools/emu/ui_text_close.py --mutation-check`) are traced.  The body
of the larger controls dispatcher (`FUN_004a4ad0`) is cited only to explain
these leaves and is not newly claimed as traced by this batch.
