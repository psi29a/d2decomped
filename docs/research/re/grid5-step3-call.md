# SRC: 5-unit grid snap and three-step call — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004de6c0` (110 bytes, one ported caller per the
gaps row; cited in `gdi-driver.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004de630` | `tile_grid_draw` | 132 bytes (`0x004de630..0x004de6b3`), thiscall `RET 8` (`ECX` view context, stack `tx`, `ty`). Projects `(tx, ty + 5)` via `FUN_00643260` (`sx = (tx - (ty + 5)) << 4`, `sy = (tx + (ty + 5)) << 3`), adds `0x28` to `sy`, asserts `DAT_007a0634` (room) non-null (line `0xdf`), adds `[view+0x3c]` / `[view+0x40]` to `(sx, sy)`, queries `FUN_00619720(room)` (`RET 4`), and when non-null calls `FUN_004de410(ECX=view, tile_list, 1, sx, sy, tx, ty)` (`RET 0x18`). Verified by `tools/emu/tile_grid_draw.py --mutation-check` | not ported |
| `FUN_004de6c0` | `grid5_step3_call` | 110 bytes (`0x004de6c0..0x004de72d`), thiscall `RET 0x10`, one callee (`FUN_004de630`). Takes object pointer in `ECX` and four stack dwords `(x, y, dx, dy)`. Snaps `bx = trunc_div(x, 5) * 5` and `by = trunc_div(y, 5) * 5` (via signed magic `0x66666667`), then calls `FUN_004de630(ECX, bx, by)`, `FUN_004de630(ECX, bx + dx, by + dy)`, and `FUN_004de630(ECX, bx + 2*dx, by + 2*dy)`. Verified by `tools/emu/grid5_step3_call.py --mutation-check` | not ported |

## `FUN_004de6c0` (`grid5_step3_call`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004de6c0..0x004de6f3` | `IMUL 0x66666667` / `SAR EDX,1` / sign-adjust / `LEA [EAX+EAX*4]` on `[EBP+8]` and `[EBP+0xc]` | snap `x` and `y` toward zero to multiples of 5 |
| `0x004de6f4..0x004de6fc` | `PUSH EBX` / `PUSH EDI` / `MOV ECX,ESI` / `CALL 0x4de630` | first call at `(bx, by)` |
| `0x004de6fd..0x004de711` | `LEA ECX,[EBX+EAX]` / `LEA EAX,[EDI+EDX]` / `CALL 0x4de630` | second call at `(bx + dx, by + dy)` |
| `0x004de712..0x004de72d` | `LEA EDX,[EBX+ECX*2]` / `LEA ECX,[EDI+EAX*2]` / `CALL 0x4de630` / epilogue `RET 0x10` | third call at `(bx + 2*dx, by + 2*dy)` and clean 4 stack words |

## Verification

```sh
cd tools/emu
.venv/bin/python grid5_step3_call.py --exe /path/to/game.exe --mutation-check
```
