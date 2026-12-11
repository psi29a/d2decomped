# Frontier: the cel descriptor draw — game.exe 1.14d

Rows of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over the function's own range, `DumpBytes` for its bytes and `XrefsTo` over the
function. Renderer slot `+0x84` is the row
[video-drivers.md](video-drivers.md) line 202 gives; the slider cels are the
range [names.tsv](names.tsv) describes for `gamemenu_slider_draw`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047e860` | `cel_descriptor_draw` | 66 bytes, two callees, three stack words, `RET 0xc`: zeroes a `0x48` byte local, stores the first stack word at its `+0` and the dword at `0x7bc964` at its `+0x34`, then calls renderer slot `+0x84` (`FUN_004f6480`) with the local, the second and third stack words, `-1`, `5` and `0`. `XrefsTo 0x47e860` on 2026-12-10 lists no reference, call or data. `tools/emu/cel_descriptor_draw.py` runs it | not compared |

## `FUN_0047e860` (`cel_descriptor_draw`)

66 bytes, `0x47e860..0x47e8a1`, `55 8b ec 83 ec 48 6a 48 8d 45 b8 …`
(`DumpBytes 0x47e860 0x47e8a8 0x10 /tmp/bk318-b.txt`; the `cc` bytes past the
`RET` are padding):

```
0047e860  PUSH EBP
0047e861  MOV EBP,ESP
0047e863  SUB ESP,0x48
0047e866  PUSH 0x48
0047e868  LEA EAX,[EBP - 0x48]
0047e86b  PUSH 0x0
0047e86d  PUSH EAX
0047e86e  CALL 0x00681ef0                ; memset(local, 0, 0x48)
0047e873  MOV ECX,dword ptr [0x007bc964] ; the slider cel
0047e879  MOV EAX,dword ptr [EBP + 0x10] ; the third stack word
0047e87c  MOV EDX,dword ptr [EBP + 0x8]  ; the first stack word
0047e87f  ADD ESP,0xc
0047e882  PUSH 0x0
0047e884  PUSH 0x5
0047e886  PUSH -0x1
0047e888  MOV dword ptr [EBP - 0x14],ECX ; local + 0x34
0047e88b  MOV ECX,dword ptr [EBP + 0xc]  ; the second stack word
0047e88e  PUSH EAX
0047e88f  MOV dword ptr [EBP - 0x48],EDX ; local + 0x00
0047e892  PUSH ECX
0047e893  LEA EDX,[EBP - 0x48]
0047e896  PUSH EDX
0047e897  CALL 0x004f6480                ; slot +0x84
0047e89c  MOV ESP,EBP
0047e89e  POP EBP
0047e89f  RET 0xc
```

The callee removes its six words with its own `RET 0x18`, as the section below
shows, so `MOV ESP,EBP` only discards the local frame and the outer `RET 0xc`
removes the entry's three stack words. The descriptor is therefore the frame at
`EBP - 0x48`, `0x48` bytes long, and the entry answers whatever the slot
answered.

### the callee

`Disasm 0x4f6480 0x4f64b0` on 2026-12-10 (`/tmp/bk318-callee.txt`) shows
`FUN_004f6480` (42 bytes, `RET 0x18`) shuffling its six words into `ECX`, `EDX`
and the stack and calling `[DAT_007c8cc0 + 0x84]`, so the entry reaches the
renderer's own cel slot through it. `XrefsTo 0x4f6480` on 2026-12-10
(`/tmp/bk318-x2.txt`) lists callers in `d2d_gfx_item_cel_draw`,
`d2d_gfx_overlay_draw_row`, `d2d_gfx_overlays_draw`, `FUN_00473a70`,
`FUN_00476460`, `FUN_004f97e0`, `FUN_004f98e0` and `FUN_00503ba0`.

`0x681ef0` is the CRT `memset` (`Disasm 0x681ef0 0x681f20`,
`/tmp/bk318-memset.txt`): `ECX` from `[ESP + 4]`, the byte from `[ESP + 8]`, the
count from `[ESP + 0xc]`.

### the field

`XrefsTo 0x7bc964` on 2026-12-10 (`/tmp/bk318-x3.txt`) lists six references:
reads in `gamemenu_slider_draw` (`0047e9f0`, `0047ea17`) and here, a read and a
write in `FUN_0047f130`, and a write in `minipanel_cels_load` (`0047f0c0`).
`gamemenu_slider_draw` draws the option slider cels from `0x7bc898..0x7bc978`,
so `0x7bc964` is one of those cels and the descriptor carries it at `+0x34`.

## the oracle

`tools/emu/cel_descriptor_draw.py` runs the entry with the `memset` and the slot
hooked. It compares the two calls with their words, the `0x48` byte descriptor
as the slot sees it, the seven registers, `ESP`, the `0x20` bytes below and at
the entry `ESP` and a guard buffer. Run
`cd tools/emu && .venv/bin/python cel_descriptor_draw.py --exe /path/to/game.exe
--mutation-check` and it prints the case and mutation totals; `--mutation-check`
plants one defect at a time and requires each to be caught.