# FUN_006b9860 — `perspective_project_point`

Traced 2026-12-18 with tools/emu/perspective_project_point.py. 174 bytes,
`0x6b9860..0x6b990e`, `RET 0xc`: x arrives in ECX, y in EDX and three stack
words follow — a depth word z, then two output pointers. It projects one world
point into screen space for the quad blitters; XrefsTo (2026-12-18) gives three
callers — `sprite_quad_cull_blit` (FUN_006b6730, four sites from 0x6b67a9, each
pushing a zero depth word), `tile_shadow_perspective_blit` (FUN_006b83a0, five
sites from 0x6b843d) and `wall_tile_perspective` (FUN_006b8950, seven sites from
0x6b8a2e) — plus a data reference at 0x74bf8c.

## Disassembly (0x6b9860..0x6b990e)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 006b9860..69 | `PUSH EBP` / `MOV EBP,ESP` / `SUB ECX,[0x981740]` / `SUB EDX,[0x981744]` | frame; the origin pair subtracts from x and y (32-bit wrap) |
| 006b986f..7d | `LEA [ECX+ECX*2]` then three `ADD` per axis | each axis times 24 |
| 006b9884..8f | `SAR EAX,0x10` / `IMUL ESI,[z],0x4cc` / `ADD ECX,ECX` / `SAR ECX,0x10` | the two axes scaled into screen units (>>16 after the *24); Zs = z*1228 from `[EBP+8]` |
| 006b9893..af | `LEA EDI,[ECX+EAX]` / `IMUL *,0x2d4` / `IMUL EDX,*,0x376` / `SHL EBX,9` / `ADD EDX,EBX` | s = the axis sum; t = s*724; depth d = t*886 + Zs<<9 (ESI keeps Zs*886 for later) |
| 006b98b1..c7 | `SUB ECX,EAX` / `MOV EAX,[0x7c9138]` / `SAR EDX,0x14` / `SUB EDX,0x1000` / `AND EDX,0x1fff` / `MOV EBX,[EDX*4+0x981748]` | w = the two screen-unit parts subtracted (ya−xa); the slope table at 0x981748 is indexed as ((d>>20)−0x1000)&0x1fff; EAX holds the 0x7c9138 global |
| 006b98ce..ef | `IMUL ECX,EBX` / `IMUL *,0x2d4` / `CDQ` / `SUB EAX,EDX` / `SHL EDI,9` / `SUB ESI,EDI` / the three `SAR`s / `ADD ECX,EAX` / `MOV [EAX],ECX` | out1 = (w*scale*724)>>20 + ((G1−sign(G1))>>1) — the CDQ makes a negative odd G1 round up before halving; v = Zs*886 − t<<9 for out2 |
| 006b98f1..907 | `MOV EAX,[0x7c913c]` / `CDQ` / `SAR ESI,0x14` / `SUB EAX,EDX` / `SAR EAX,1` / `POP EDI` / `LEA ECX,[ESI+EAX−0x20]` / `POP ESI` / `MOV [EDX],ECX` | out2 = (v>>10*scale)>>20 + ((G2−sign(G2))>>1) − 0x20, stored at the second pointer (`[EBP+0x10]`) |
| 006b9909..0e | `POP EBX` / `POP EBP` / `RET 0xc` | the frame unwinds (EBX/ESI/EDI pushed at entry are restored); the caller compensates the three words |

## Reading

The globals match what tile_shadow_perspective_blit.py already documents:
0x7c9138 / 0x7c913c are the view width/height globals, and 0x981748 holds
0x2000 dwords of "projected slopes" indexed by depth — a nearer point picks a
larger slope, which is how the isometric zoom works. The CDQ; SUB EAX,EDX;
SAR pattern means each half-term is (G − sign(G)) >> 1, so an odd negative G
rounds toward zero before halving; with the positive view globals in practice it
is simply G >> 1.

The z word only feeds the depth and out2's Zs term: quad blitters push 0 for it,
while the tile-shadow and wall-tile paths use it as the corner's height. A port
must keep the arithmetic 32-bit wrapping at each step — the products overflow
deliberately for far corners.

## Oracle

The rig writes its own origin pair, the two half-term globals and a per-index
pattern over the slope table, then runs the real function over junk-filled output
buffers; the model replays the formula word by word and compares both output
words, the untouched guard words around them, the kept EBX/ESI/EDI and ESP after
return. Six fixed cases cover an off-origin corner with odd negative half
globals, a plain screen corner, both axes behind the origin, a depth that wraps
the biased index near zero, a far corner wrapped once around the table and coordinates
at the signed extremes; random cases re-roll coordinates, depth and globals.
Eight planted defects — `origin_not_subtracted`, `swaps_w_sign`, `drops_z`,
`index_bias_dropped`, `table_mask_narrowed`, `coord_shift_unsigned`,
`halve_plain` and `y_bias_positive` — are caught at the default count and at
`--count 1` (2026-12-18).

```
cd tools/emu && .venv/bin/python perspective_project_point.py --exe /path/to/game.exe --mutation-check
```