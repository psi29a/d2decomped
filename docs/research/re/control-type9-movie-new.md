# SOURCE: the type 9 control movie new — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `00506b70` (193
bytes), status `cited` on 2026-12-17 (`python3 tools/gaps.py`): module SRC,
file `Src/D2WinSmack.cpp`, one caller, three callees. The cites are the
kind-9 row of char-create-table.md's per-kind dispatch table (:192,
`FUN_00506b70`, "(unknown)") and the two frontier-ring.md rows for the
handlers this constructor installs (:268 `control_type9_video_frame`, :269
`control_type9_run_callback`, the latter naming "the constructor
`FUN_00506b70`" that writes the kind and the two flag bits). The oracle is
`tools/emu/control_type9_movie_new.py`; the queue item that brought it here
is BK741. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x506b70 0x506c2f /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00506b70` | `control_type9_movie_new` | 193 bytes, `RET 0xc`, three stack words plus the pair in ECX/EDX (the kind-9 row of `FUN_004f93c0` passes record +4 in ECX and +8 in EDX and pushes +0x20, +0x10 and +0xc): debug-allocates 0x150 bytes through `FUN_0040b380` (tag `.\Src\D2WinSmack.cpp` at 0x6dd00c, line 0x23, flag 0), zeroes the block with the real memset `FUN_00681ef0`, sets the kind 9 at +0, ORs the dwords at 0x6ce268 and 0x6ce270 into the flag word +8, stores the pair at +0xc/+0x10 (the fields `control_type9_pair_store` writes), arg0 at +0x14, arg1 at +0x18, the handlers `control_type9_video_frame` (0x506a90) and `control_type9_run_callback` (0x506b10) at +0x1c/+0x24, arg2 at +0x34 (the callback slot `control_type9_run_callback` reads), keeps +0x28..+0x3c and +0x140/+0x144 zero, computes +0x148 = ECX + trunc((arg0 − 0x1D4)/2) and +0x14c = EDX + trunc((arg1 − 0x3C)/2), with both halves signed division truncated toward zero after 32-bit wrapping, appends the block with `FUN_004f9210` and answers it. `XrefsTo 0x506b70` on 2026-12-17 lists one caller, `FUN_004f93c0` at 0x4f9544. `tools/emu/control_type9_movie_new.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md). The name
follows the kind-9 family in names.tsv (`control_type9_movie_set` at
00506910 is the setter this control's video frame runs) and the kind-10
constructor `d2win_progressbar_new` (char-create-table.md:193, the same
tail through `FUN_004f9210`).

## `FUN_00506b70` (`control_type9_movie_new`)

193 bytes, `0x506b70..0x506c30`, `55 8b ec 53 56 57 6a 00 8b fa 8b d9 6a 23 …`
(read from the PE image at the file offset of `0x506b70`, 2026-12-17):

```
00506b70  PUSH EBP
00506b71  MOV EBP,ESP
00506b73  PUSH EBX
00506b74  PUSH ESI
00506b75  PUSH EDI
00506b76  PUSH 0x0                       ; the alloc flag word
00506b78  MOV EDI,EDX                    ; the pair kept
00506b7a  MOV EBX,ECX
00506b7c  PUSH 0x23                      ; the alloc line word
00506b7e  MOV EDX,0x6dd00c               ; ".\Src\D2WinSmack.cpp"
00506b83  MOV ECX,0x150
00506b88  CALL 0x0040b380                ; the debug allocator
00506b8d  PUSH 0x150
00506b92  MOV ESI,EAX
00506b94  PUSH 0x0
00506b96  PUSH ESI
00506b97  CALL 0x00681ef0                ; memset(block, 0, 0x150)
00506b9c  MOV EDX,[EBP + 0x8]            ; arg0
00506b9f  MOV ECX,[EBP + 0xc]            ; arg1
00506ba2  MOV dword ptr [ESI],0x9        ; the kind tag
00506ba8  MOV EAX,[0x006ce268]
00506bad  OR dword ptr [ESI + 0x8],EAX
00506bb0  MOV EAX,[ESI + 0x8]
00506bb3  OR EAX,[0x006ce270]
00506bb9  MOV dword ptr [ESI + 0x14],EDX ; arg0
00506bbc  MOV dword ptr [ESI + 0x8],EAX  ; the two flag dwords ORed
00506bbf  XOR EAX,EAX
00506bc1  MOV dword ptr [ESI + 0x3c],EAX
00506bc4  MOV dword ptr [ESI + 0x28],EAX
00506bc7  MOV dword ptr [ESI + 0x2c],EAX
00506bca  MOV dword ptr [ESI + 0x30],EAX
00506bcd  MOV EAX,[EBP + 0x10]           ; arg2
00506bd0  MOV dword ptr [ESI + 0x34],EAX ; the callback slot
00506bd3  XOR EAX,EAX
00506bd5  MOV dword ptr [ESI + 0xc],EBX  ; the pair
00506bd8  MOV dword ptr [ESI + 0x10],EDI
00506bdb  MOV dword ptr [ESI + 0x18],ECX ; arg1
00506bde  MOV dword ptr [ESI + 0x1c],0x506a90
00506be5  MOV dword ptr [ESI + 0x24],0x506b10
00506bec  MOV byte ptr [ESI + 0x40],0x0
00506bf0  MOV dword ptr [ESI + 0x140],EAX
00506bf6  MOV dword ptr [ESI + 0x144],EAX
00506bfc  LEA EAX,[EDX + 0xfffffe2c]     ; arg0 - 0x1D4
00506c02  CDQ
00506c03  SUB EAX,EDX
00506c05  SAR EAX,0x1                    ; halved, a negative delta rounding up
00506c07  ADD EAX,EBX
00506c09  MOV dword ptr [ESI + 0x148],EAX
00506c0f  LEA EAX,[ECX + -0x3c]          ; arg1 - 0x3C
00506c12  CDQ
00506c13  SUB EAX,EDX
00506c15  SAR EAX,0x1
00506c17  ADD ESP,0xc                    ; the three argument words
00506c1a  ADD EAX,EDI
00506c1c  PUSH ESI
00506c1d  MOV dword ptr [ESI + 0x14c],EAX
00506c23  CALL 0x004f9210                ; the control-list append
00506c28  POP EDI
00506c29  MOV EAX,ESI
00506c2b  POP ESI
00506c2c  POP EBX
00506c2d  POP EBP
00506c2e  RET 0xc
```

The kind tag, the flag OR and the handler stores are the ones
frontier-ring.md:269 attributes to this constructor ("writes the kind and
the two flag bits itself (0x506ba2..0x506bbc)", "installs this address at
+0x24 (0x506be5) and the callback it was handed at +0x34 (0x506bd0)"); the
data reference at 00506bde is the one
`control_type9_video_frame`'s `XrefsTo` lists (frontier-ring.md:268). The
two flag dwords are the leading entries of the `1 << i` table the bit helpers
index — the words 1 and 4 in the shipped image, as the
`control_type9_run_callback` oracle asserts — so the flag word +8 comes out
with bits 0 and 2 set, which is what +8 must carry for the video frame and
the run callback to run. The pair fields +0xc/+0x10 are the ones
`control_type9_pair_store` writes (frontier-ring.md:266), and the
`+0x148`/`+0x14c` words this constructor computes are the pair of fields
that setter stores again.

## Helpers

- The debug allocator (`FUN_0040b380`; collision.md:4300 "FUN_0040b380(ECX =
  4, EDX = file, line 0x25, 0) allocates" — the same size/tag/line/flag
  pattern): here ECX 0x150, EDX the tag `.\Src\D2WinSmack.cpp` at 0x6dd00c
  (read from the PE image, 2026-12-17), the line 0x23 and the flag 0 pushed.
  The callee cleans its two words; the oracle hooks it as a recorder and
  hands back a scripted block.
- The memset (`FUN_00681ef0`; cel-descriptor-draw.md:29 "CALL 0x00681ef0 ;
  memset(local, 0, 0x48)"): cdecl, bare `RET`, the caller's `ADD ESP,0xc`
  clearing its words. For fill 0 and length 0x150 the body takes the path at
  0x681f1c, whose `PUSH EDI` leaves the pair word at frame −0x24; the oracle
  runs it as game.exe code on a dirty block, so a missed zeroing shows up.
- The control-list append (`FUN_004f9210`; char-create-table.md:214 "Then
  FUN_004f9210 adds it to the control list", the same tail the kind-8 and
  kind-12 constructors use at :231 and :244): one stack word, the callee
  cleans it; the oracle hooks it as a recorder.

## Registers at the `RET`

EAX: the block (the `MOV EAX,ESI` at `0x506c29`, after the append). ECX:
arg1 (the reload at `0x506b9f` is the last write; the hooks leave the other
registers as they were). EDX: the sign of arg1 − 0x3C (the `CDQ` at
`0x506c12` is the last write: 0 or 0xFFFFFFFF). EBX, ESI, EDI and EBP come
back as they went in: the pushes at `0x506b73`..`0x506b75` are the pops at
`0x506c28`..`0x506c2d`. ESP lands on the entry value plus 0x10; the
`RET 0xc` pops the return word and the three argument words.

## The caller

`XrefsTo 0x506b70` on 2026-12-17 lists one site: `004f9544 -> 00506b70
[UNCONDITIONAL_CALL]` in `FUN_004f93c0`, the per-kind record processor
char-create-table.md:180 describes, reached from `register_record` at :177
with the record `&DAT_00708d10 + N * 0x30`. The kind-9 row window
`0x4f9532..0x4f9544`:

```
004f9532  MOV ECX,[EAX + 0x20]
004f9535  MOV EDX,[EAX + 0x10]
004f9538  PUSH ECX                       ; arg2 = record +0x20
004f9539  MOV ECX,[EAX + 0xc]
004f953c  PUSH EDX                       ; arg1 = record +0x10
004f953d  MOV EDX,[EAX + 0x8]
004f9540  PUSH ECX                       ; arg0 = record +0xc
004f9541  MOV ECX,[EAX + 0x4]
004f9544  CALL 0x00506b70                ; ECX = record +4, EDX = record +8
```

So the pair the constructor keeps at +0xc/+0x10 is the record's +4/+8 words
(the x/y of the row, as the kind-8 row above at `0x4f9523`..`0x4f9529`
passes them), arg0/arg1 are the record's +0xc/+0x10 words — the two words
that feed the +0x148/+0x14c centering fields — and arg2 is the record's
+0x20 word, the callback the control runs.

## Reproducing

```
cd tools/emu && .venv/bin/python control_type9_movie_new.py --exe /path/to/game.exe --mutation-check
```

40 cases and 45 planted defects, 16 of the cases fixed: the shipped flag
words with typical coordinates, both deltas negative and odd (the residual
EDX −1), the boundary deltas 0, the large values on both sides, the deltas
wrapping, the inputs zero, the pair equal, the y delta negative and even,
the high bit set on arg0 and arg1, both deltas negative and even, disjoint
flag halves, the small positive odd deltas, arg0 wrapping below the base,
the pair large and distinct, the x delta 2 and tiny coordinates with the
flags one bit apart. The oracle runs game.exe's own code for the body over a
dirty fake block with the two flag globals driven per case, frame sentinels
below the entry ESP and the return word plus the three arguments above it;
it claims the allocator's size, tag, line and flag, the zeroing, the kind
tag, the flag OR, the pair and argument stores, the two handler pointers,
the callback slot, the two centering words (the halving truncating toward zero
after dword wrapping), the append's word and the registers the `RET` keeps.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00506990` | video closed, its temp file deleted | plays videos from the archives' bytes (apps/d2d/frontend/video.hpp) |
