# FUN_004fd470 — `image_band_tile_draw`

The method a kind-2 control carries at `+0x1c`: `FUN_004fd770` allocates the 0x54-byte
control, writes the marker 2 at `+0` and stores this function at `+0x1c` (0x4fd7d8), the
way it stores `widget_entry_hit_dispatch` at `+0x24` (widget-entry-hit-dispatch.md).
XrefsTo turns up that single data reference and no call site, so dispatch runs through
the control's method table.

## The disassembly (0x4fd470..0x4fd59a)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x4fd47b | `MOV ESI,ECX` / `CMP dword ptr [ESI],2` + `JZ` | the control in ECX; word 0 must be 2 |
| 0x4fd483..0x4fd49d | `PUSH 0x10f` / `CALL FUN_00408090` / `PUSH EAX` / `PUSH DAT_0x6cc837` / `CALL FUN_00408a60` / `ADD ESP,0xc` / `PUSH -1` / `CALL FUN_00681e09` | the abort trio: `assert_caller_address(0x10f)`, the diagnostic with that address and the line, then the fatal exit (runtime-support.md "The internal-error path") |
| 0x4fd4a2 / 0x4fd4a5 | `MOV EDI,[ESI+0x4c]` / `MOV EBX,[ESI+0x50]` | the two split words, `a` and `b` |
| 0x4fd4aa..0x4fd4bb | `LEA EAX,[EBP-0xa8]` / `PUSH 0x48` / `PUSH 0` / `CALL FUN_00681ef0` / `MOV [EBP-0x74],[ESI+4]` | the 72-byte local cleared by the CRT memset, then the `+4` word at local `+0x34` |
| 0x4fd4be..0x4fd523 | the cut arrays | `X = {0, a, 0x100-a, 0x100}`, `Y = {0, b, 0x100-b, 0x100}`, `WX = {w, w+a, w+h-a, w+h}`, `WY = {u-v, u-v+b, u-b, u}` from `+0xc`, `+0x10`, `+0x14`, `+0x18`; local `+0` and local `+0x40` get the dword 0 |
| 0x4fd526..0x4fd58d | `XOR EBX,EBX` then `ADD EBX,4` / `CMP EBX,0xc` and an inner `XOR EDI,EDI` / `ADD EDI,4` / `CMP EDI,0xc` | three outer steps over the `Y`/`WY` pairs, three inner steps over the `X`/`WX` pairs |
| 0x4fd55f..0x4fd57a | `LEA EDX,[EBP-0xa8]` / `PUSH EDX` / `LEA EAX,[EBP-0x50]` / `PUSH EAX` / `LEA ESI,[EBP-0x60]` / `CALL FUN_004fd340` | `tile_rect_fill(A*, state*)` with ESI pointing at the clip block (frontier-ring.md) |
| 0x4fd58f..0x4fd59a | `MOV EAX,1` / `MOV ESP,EBP` / `POP EBP` / `RET` | the answer 1; no stack argument |

Two hundred and ninety-nine bytes (0x12b, the final `RET` at 0x4fd59a), thiscall, no stack argument. Each of the nine calls
hands `tile_rect_fill` the target pair block at `[EBP-0x50]` (`X[j], X[j+1], Y[i], Y[i+1]`),
the clip block in ESI (`WX[j], WX[j+1], WY[i], WY[i+1]`) and the cleared local as its
passthrough word. When `h` is 0x100 the `WX` entries read as `w`, `w+a`, `w+(0x100-a)`,
`w+0x100`, so the clip pairs line up with the target pairs cut by `a` and `0x100-a`; the
constructor leaves `+0x4c` and `+0x50` at 0, so a freshly built control splits at 0.

```sh
cd tools/emu
.venv/bin/python image_band_tile_draw.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fd470` | `image_band_tile_draw` | Thiscall on a kind-2 control, no stack argument, returns 1. Word 0 must be 2, else `assert_caller_address(0x10f)`, the diagnostic `FUN_00408a60(DAT_0x6cc837, address, 0x10f)` and `FUN_00681e09(-1)` run. It clears a 72-byte local, stores the control's `+4` word at local `+0x34` and 0 at local `+0` and `+0x40`, builds the four cut arrays above and calls `tile_rect_fill` nine times over a 3x3 band grid, with the local as the passthrough word. The control block itself is only read. XrefsTo: one data reference, `FUN_004fd770` at 0x4fd7d8 (measured 2026-12-13) | no counterpart found in the tree |

## What belongs to it

The abort trio is the family's shape: `control_set_state5` (`FUN_004fd170`) and
`widget_entry_hit_dispatch` (`FUN_004fd5d0`) run the same three calls with their own line
numbers, and `FUN_00408090` is `assert_caller_address` (runtime-support.md). The callee is
`tile_rect_fill`, which walks the target rectangle by tile and calls
`renderer_cel_clipped` per tile (video-drivers.md), so this function decides which bands of
the control get drawn and where each band's clip rectangle sits.

The local at `[EBP-0xa8]` is the same 0x48-byte draw parameter block src-frame-draw.md
describes (`frame_pair_draw`, `FUN_0045fbc0`): cleared with the memset at `0x681ef0`, one
word stored at `+0x34`, the `+0` and `+0x40` words cleared. Here the word at `+0x34` comes from the control's `+4` field, which
`FUN_004fd770` fills from its third argument.

## Oracle

`tools/emu/image_band_tile_draw.py` builds a guard-banded control block with the eight words
the draw reads, calls the function with ECX pointing at it, and hooks `tile_rect_fill`
(nstack 2) to read both pair blocks, the local's offset from the caller's EBP — still live at
the hook — and its 18 dwords. The three abort calls are hooked too; `FUN_00681e09` raises,
because game.exe exits there. Nine fixed shapes cover the ordinary case, the zeros
`FUN_004fd770` leaves behind, negative bases, `a` past the middle, tiny bands, the wrap
shapes and three markers on the abort path, and the random sweep draws arbitrary words.
The control block and both guard bands must come back byte-identical.

Twenty-one mutants are planted: the gate widened and inverted, the abort line and the
diagnostic word order, the band frame at 0x80, the `WX` base read from `+0x10`, three cut
array arithmetic slips, the loop stride and bound, the loop order, the two axes exchanged,
the clip block copying the target block, the two blocks exchanged, three storage slips in
the local, the passthrough offset, the local's dwords left out of the observation and the
return value. Each is caught at `--count 1` as well as on the default run.

## The other kind-2 draw (`FUN_004fd1f0`)

`FUN_004fd6c0` (the record processor's kind 2, char-create-table.md) builds
a 0x4c-byte control and stores **`FUN_004fd1f0`** at its `+0x1c` (the data
reference at `0x4fd72d`; no call reaches it), with `widget_entry_hit_dispatch`
at `+0x24`, flags 1 and 4 at `+8`, the cel at `+4`, x `+0xc`, y `+0x10`,
width `+0x14`, height `+0x18`, the first frame `+0x40` (0) and the draw mode
`+0x44` (5). Read from the disassembly (`0x4fd1f0..0x4fd335`):

- Fastcall control; word 0 not 2 is the abort trio with line 0xb6.
- Without flag 4 or flag 1 it returns 0; with no cel, 1 and nothing drawn.
- The cel is laid in 256-pixel squares, a frame each, from `+0x40` up:
  `(width + 0xff) >> 8` columns from x by 0x100, first
  `((height + 0xff) >> 8) − 1` rows from y − height + 0x101 down by 0x100,
  then the last row at y (bottoms, as `0x4f6480` draws), each with the mode
  at `+0x44`. Returns 1.

d2d: not compared; its front end draws each screen's background itself.
