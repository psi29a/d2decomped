# Frontier: the point rect draw — game.exe 1.14d

Rows of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over the function's own range, `DumpBytes` for its bytes and `XrefsTo` over the
function. The callee is the rectangle filler `FUN_006c90e0` and the import is
`SetRect` at `0x6cc498`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006c91d0` | `point_rect_draw` | 66 bytes, two callees, one stack word, `RET 0x4`: fastcall on a point in `ECX` with a count in `DL`; a count of 0 does nothing, and otherwise `SetRect` builds `point - (count - 1) .. point + count` and `FUN_006c90e0` draws it with the stack word's low byte in `EDX`. `XrefsTo 0x6c91d0` on 2026-12-10 lists one data reference, `0074c55c`. `tools/emu/point_rect_draw.py` runs it | not compared |

## `FUN_006c91d0` (`point_rect_draw`)

66 bytes, `0x6c91d0..0x6c9211`, `55 8b ec 83 ec 10 84 d2 74 32 80 c2 ff 0f b6 c2 …`
(`DumpBytes 0x6c91d0 0x6c9218 0x10 /tmp/bk320-b.txt`; the `cc` bytes past the
last `RET` are padding):

```
006c91d0  PUSH EBP
006c91d1  MOV EBP,ESP
006c91d3  SUB ESP,0x10
006c91d6  TEST DL,DL
006c91d8  JZ 0x006c920c                  ; a count of 0 draws nothing
006c91da  ADD DL,0xff                    ; count - 1
006c91dd  MOVZX EAX,DL
006c91e0  MOV EDX,dword ptr [ECX + 0x4]  ; the point's top
006c91e3  MOV ECX,dword ptr [ECX]        ; the point's left
006c91e5  PUSH ESI                       ; the saved ESI
006c91e6  LEA ESI,[EDX + EAX*0x1 + 0x1]  ; top + count
006c91ea  PUSH ESI
006c91eb  LEA ESI,[ECX + EAX*0x1 + 0x1]  ; left + count
006c91ef  PUSH ESI
006c91f0  SUB EDX,EAX                    ; top - count + 1
006c91f2  PUSH EDX
006c91f3  SUB ECX,EAX                    ; left - count + 1
006c91f5  PUSH ECX
006c91f6  LEA EAX,[EBP + -0x10]          ; the rectangle on the frame
006c91f9  PUSH EAX
006c91fa  CALL dword ptr [0x006cc498]    ; SetRect, stdcall, five words
006c9200  MOV DL,byte ptr [EBP + 0x8]    ; the stack word's low byte only
006c9203  LEA ECX,[EBP + -0x10]
006c9206  CALL 0x006c90e0                ; the rectangle filler
006c920b  POP ESI                        ; the saved ESI
006c920c  MOV ESP,EBP
006c920e  POP EBP
006c920f  RET 0x4
```

The rectangle spans `left - (count - 1)` to `left + count` on the x axis, a
width of `2 * count` pixels, and the same for the point's top. `SetRect` is
stdcall here: it pops its five words, which is why the `PUSH ESI` at `0x6c91e5`
and the `POP ESI` at `0x6c920b` bracket the argument pushes and leave the
caller's `ESI` in place.

`MOV DL,byte ptr [EBP + 0x8]` writes one byte, so the filler's `EDX` argument
carries the upper 24 bits `SetRect` left behind. The oracle's stub pins those
with `SENTINEL` and then writes the four edges the way `SetRect` assigns them.

The rectangle lands at `ENTRY_ESP - 0x14`, i.e. `EBP - 0x10`, and the filler's
return word at `ENTRY_ESP - 0x1c`. The fifth `SetRect` word, `left + count`,
stays at `ENTRY_ESP - 0x20` because the stdcall stub moves `ESP` past it.

## The driver table at `0x74c53c..`

`XrefsTo 0x6c91d0` lists one data reference and no call, and reading the writable
`.data` section with `pefile` shows why: `0x74c53c..` holds a run of consecutive
GDI entry points. `0x6c90e0` sits at `0x74c558` and `0x6c91d0` at `0x74c55c`,
next to each other.

| Address | Value |
|---|---|
| `0x74c53c` | `0x6c88a0` |
| `0x74c540` | `0x6c8750` |
| `0x74c544` | `0x6c94b0` |
| `0x74c548` | `0x6c93a0` |
| `0x74c54c` | `0x6c9290` |
| `0x74c550` | `0x6c8f70` |
| `0x74c554` | `0x6c9030` |
| `0x74c558` | `0x6c90e0` |
| `0x74c55c` | `0x6c91d0` |
| `0x74c560` | `0x6c8a60` |
| `0x74c564` | `0x6c8c00` |
| `0x74c568` | `0x6c8c80` |
| `0x74c56c` | `0x6c9270` |
| `0x74c570` | `0x6c8970` |
| `0x74c574` | `0x6c8a40` |
| `0x74c578` | `0x6c88b0` |
| `0x74c57c` | `0x6c7af0` |

The slot numbers [names.tsv](names.tsv) already gives for `gdi_draw_wall_blocks`
(`FUN_006c93a0`, slot `+0xa0` at `0x74c548`) and `gdi_draw_tile`
(`FUN_006c95d0`, slot `+0x7c` at `0x74c524`) both put the table base at
`0x74c4a8`, which makes the two neighbours here slot `+0xb0` and slot `+0xb4`.
`docs/research/re/gdi-driver.md` does not describe this table yet.

## `FUN_006c90e0`, the rectangle filler

232 bytes. It takes `ECX` as a rectangle of four words `{+0x0 left, +0x4 top,
+0x8 right, +0xc bottom}` and `EDX` as a mode, stores the mode at `[EBP - 4]`,
runs the internal error path on line `0x15e` when `left > right` and on line
`0x15f` when `top > bottom`, then clamps the rectangle against the screen width
at `[0x7c9138]` and the screen height at `[0x7c913c]` before drawing. The
oracle hooks it, so its own body is outside this claim.

## Reproducing

```
cd tools/emu && .venv/bin/python point_rect_draw.py --exe /path/to/game.exe --mutation-check
```

300 cases and 18 planted defects, five of the cases fixed: a count of 0, a count
of 1, a count of `0x7f`, a negative point and a mode whose two halves differ.