# SOURCE: the D2Win cursor draw — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited` on 2026-12-17
(`python3 tools/gaps.py`): `004f97e0` (138 bytes, Src/D2WinMain.cpp, one
caller) — d2win-messages.md "The cursor draw" describes it, and
cel-descriptor-draw.md lists `FUN_004f97e0` among the callers of
`FUN_004f6480` — but it had no oracle of its own. The queue item that brought
it here is BK727. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp \
        -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x4f97e0 0x4f9870 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004f97e0` | `d2win_cursor_draw` | 138 bytes, two callees, no stack arguments, plain `RET`: a clear cursor cel (`DAT_007d5594`) or a clear mouse-in-window flag (`DAT_0072dc3c`) skips to the epilogue keeping the entry `EAX`; otherwise the mouse position is kept in `DAT_007d5598` / `DAT_007d559c`, a `0x48`-byte record on the frame is zeroed with the CRT `memset` (`0x681ef0`), takes `DAT_007d55a0` at its `+0` and the cel at its `+0x34`, and `FUN_004f6480` (the cel descriptor draw, `RET 0x18`) is called with the record, a clamped x, a clamped y − 1, `-1`, `5` and `0`. `XrefsTo 0x4f97e0` on 2026-12-17 lists one call, `0x4f9a5d` in `FUN_004f98e0` (`d2win_frame_draw`). `tools/emu/d2win_cursor_draw.py` runs it | `menu_hand` (apps/d2d/frontend/menu_hand.hpp): the menus keep `ohand`'s first frame, a row above the mouse, and never turn or press it as the game's cursor does (`cursor_draw`). `tools/emu/menu_hand.py`, tests/test_menu_hand.cpp |

The **d2d** column is as in [game-frontier.md](game-frontier.md).

## `FUN_004f97e0` (`d2win_cursor_draw`)

138 bytes, `0x4f97e0..0x4f9869`, `55 8b ec 83 ec 48 53 8b 1d 94 55 7d 00 85
db 74 74 83 3d 3c dc 72 00 00 74 6b …` (`DumpBytes 0x4f97e0 0x4f986a 0x20
/tmp/bk727-b.txt`):

```
004f97e0  PUSH EBP
004f97e1  MOV EBP,ESP
004f97e3  SUB ESP,0x48                   ; the 0x48-byte record at [EBP-0x48]
004f97e6  PUSH EBX                       ; the saved EBX, both paths pop it
004f97e7  MOV EBX,dword ptr [0x007d5594] ; the cursor cel
004f97ed  TEST EBX,EBX
004f97ef  JZ 0x004f9865                  ; a null cel keeps the entry EAX
004f97f1  CMP dword ptr [0x0072dc3c],0x0 ; the mouse in the window
004f97f8  JZ 0x004f9865                  ; a zero flag keeps the entry EAX
004f97fa  PUSH ESI                       ; the saved ESI, past both guards
004f97fb  MOV ESI,dword ptr [0x007d55a4] ; the mouse x
004f9801  PUSH EDI                       ; the saved EDI, past both guards
004f9802  MOV EDI,dword ptr [0x007d55a8] ; the mouse y
004f9808  PUSH 0x48
004f980a  LEA EAX,[EBP + -0x48]
004f980d  PUSH 0x0
004f980f  PUSH EAX
004f9810  MOV dword ptr [0x007d5598],ESI ; keep the mouse x
004f9816  MOV dword ptr [0x007d559c],EDI ; keep the mouse y
004f981c  CALL 0x00681ef0                ; memset(record, 0, 0x48)
004f9821  ADD ESP,0xc
004f9824  MOV ECX,dword ptr [0x007d55a0] ; the record's first word
004f982a  XOR EDX,EDX
004f982c  TEST EDI,EDI
004f982e  SETLE DL                       ; DL = 1 when y <= 0
004f9831  XOR EAX,EAX
004f9833  PUSH 0x0
004f9835  PUSH 0x5
004f9837  PUSH -0x1
004f9839  MOV dword ptr [EBP + -0x48],ECX ; record +0
004f983c  LEA ECX,[EBP + -0x48]          ; the record, in ECX for the call
004f983f  SUB EDX,0x1
004f9842  AND EDX,EDI                    ; y <= 0 -> 0, y > 0 -> y
004f9844  SUB EDX,0x1                    ; ... minus 1: y <= 0 -> -1
004f9847  TEST ESI,ESI
004f9849  SETLE AL                       ; AL = 1 when x <= 0
004f984c  PUSH EDX                       ; the clamped y - 1
004f984d  MOV dword ptr [EBP + -0x14],EBX ; record + 0x34 = the cel
004f9850  MOV dword ptr [EBP + -0x8],0x0 ; record + 0x40 = 0, spelled out
004f9857  SUB EAX,0x1
004f985a  AND EAX,ESI                    ; x <= 0 -> 0, x > 0 -> x
004f985c  PUSH EAX                       ; the clamped x
004f985d  PUSH ECX                       ; the record
004f985e  CALL 0x004f6480                ; the cel descriptor draw, RET 0x18
004f9863  POP EDI
004f9864  POP ESI
004f9865  POP EBX
004f9866  MOV ESP,EBP
004f9868  POP EBP
004f9869  RET
```

## The two guards

`XrefsTo 0x4f97e0` on 2026-12-17 (`/tmp/bk727-x.txt`) lists one call,
`0x4f9a5d` in `FUN_004f98e0` (`d2win_frame_draw`), after the controls' draws
(d2win-messages.md "The frame"). The cel handle `DAT_007d5594` is written by
`set_7d5594` (names.tsv), and `d2d_frontend_screen_run` passes the
`ui\CURSOR\ohand` handle `0x77971c` (frontend-menu-table.md); the
mouse-in-window flag `DAT_0072dc3c` is set by row 0 of the `0x72dc48` table and
cleared by rows 1 and 2 (d2win-messages.md). Either test clear and the two
`JZ`s land on the epilogue: `EBX` was pushed before the first test, so it pops
on both paths, while `ESI`/`EDI` are pushed after them, so the early paths keep
the entry `ESI`/`EDI` and answer the entry `EAX`.

## The clamps

The x clamp is `XOR EAX,EAX / TEST ESI,ESI / SETLE AL / SUB EAX,0x1 / AND
EAX,ESI`: `x > 0` keeps `x`, `x <= 0` gives 0. The y clamp adds the final
`SUB EDX,0x1` after the `AND`: `y > 0` gives `y - 1`, and `y <= 0` gives
`0 - 1 = -1`, so a mouse at or above the window's top edge reaches the slot as
−1. d2win-messages.md states the rule as "a negative x or y taken as 0 first",
with the `− 1` applied to the y word.

## The record

The CRT `memset` `0x681ef0` (cel-descriptor-draw.md "the callee") zeroes
`[EBP-0x48 .. EBP-0x1]`. Then `+0` takes `DAT_007d55a0` — only `FUN_004f8f10`
writes that global, with 0 (d2win-messages.md) — `+0x34` takes the cel from
`EBX`, and `+0x40` is stored 0 by `MOV dword ptr [EBP - 0x8],0x0`
(`c7 45 f8 00 00 00 00`) although the memset had already zeroed it. The six
words the slot receives, in stack order, are the record, the clamped x, the
clamped y − 1, `-1`, `5` and `0`; the caller pushes them in the opposite order
(`0`, `5`, `-1`, y, x, then record); `FUN_004f6480` removes them with its own
`RET 0x18`, so the caller adds nothing to `ESP` after the call. At the `RET`:
`EAX` is the slot's answer, `ECX` still holds the record's address and `EDX`
still holds the clamped y − 1; `EBX`, `ESI` and `EDI` are the entry values.

## Reproducing

```
cd tools/emu && .venv/bin/python d2win_cursor_draw.py --exe /path/to/game.exe --mutation-check
```

40 cases and 29 planted defects, ten of the cases fixed: a plain frame, a null
cel, a zero mouse flag, a negative x, both coordinates at `0x7fffffff`, a
negative y, zeros, a one-by-one mouse, a signed-negative x and any-nonzero
mouse flag. The oracle hooks the CRT memset as a recorder that zeroes its span
and `FUN_004f6480` as a recorder that answers the case's value; the stack
under the entry `ESP` is pre-filled with a pattern that has no zero byte, so a
record the memset missed shows. Runs on 2026-12-17: the default count answers
`ok: 40 cases` with 29 mutants caught, and `--count 1` answers `ok: 10 cases`
with the 29 mutants caught.
