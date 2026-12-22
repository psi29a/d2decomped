# SRC: DirectDraw Smacker palette-mapped 2D blit — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00513380` (113 bytes, `Src/ddSmack.cpp`; cited in
`gdi-driver.md` and `bugs.md` as the DirectDraw Smacker blit paired with
`FUN_005135f0`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00513380` | `ddsmack_blit_palette` | 113 bytes (`0x00513380..0x005133f0`), `RET 0x4`, no calls. Takes rect pointer in `EAX` (`+0x8` = `x`, `+0xc` = `bottom`), row count in `ECX`, and pixel width at `[EBP+0x8]`. Exits early when `DAT_008816b0` is null or row count is zero. Starts destination at `(bottom - rows) * DAT_007c9138 + x + DAT_007c9154`, maps `width` bytes per row through the 256-byte table at `DAT_008815b0`, and advances destination by `DAT_007c9138` and source by `width`. Verified by `tools/emu/ddsmack_blit_palette.py --mutation-check` | not ported |

## `FUN_00513380` (`ddsmack_blit_palette`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00513380..0x00513394` | `MOV EDX,[0x8816b0]` / `TEST EDX,EDX` / `JE 0x5133e9` | null source buffer guard |
| `0x00513395..0x005133ad` | `MOV ECX,[EAX+0xc]` / `SUB ECX,EDI` / `IMUL ECX,[0x7c9138]` / `ADD ECX,[EAX+0x8]` / `ADD ECX,[0x7c9154]` / `TEST EDI,EDI` / `JE 0x5133e9` | compute first row destination address and guard zero row count |
| `0x005133ae..0x005133e8` | outer row loop / inner byte loop via `MOV BL,[EBX+0x8815b0]` / `ADD ECX,[0x7c9138]` / `ADD EDX,ESI` | translate each source pixel through `DAT_008815b0` into framebuffer |
| `0x005133e9..0x005133f0` | `POP EDI` / `POP ESI` / `MOV ESP,EBP` / `POP EBP` / `RET 4` | restore callee-saved registers and clean width argument |

## Verification

```sh
cd tools/emu
.venv/bin/python ddsmack_blit_palette.py --exe /path/to/game.exe --mutation-check
```
