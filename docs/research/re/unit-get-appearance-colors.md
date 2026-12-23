# Units: appearance color array getter (`FUN_00463130`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00463130` (70 bytes; cited in `docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00463130` | `unit_get_appearance_colors` | 70 bytes (0x00463130..0x00463175), __fastcall uint32(ECX=out_buf, EDX=buf_len), RET. Obtains unit via FUN_00463dd0; returns 0 if buf_len<16 or unit==0; else prefills out_buf with 0xFF, calls FUN_0063e510(unit, &scratch, out_buf), returns 1. Verified by tools/emu/unit_get_appearance_colors.py --mutation-check | not ported |

## `FUN_00463130` (`unit_get_appearance_colors`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00463130..0x00463149` | `eax = FUN_00463dd0(); if (buf_len < 0x10 \|\| !eax) return 0` | validate buffer length and unit |
| `0x0046314a..0x00463157` | `fill 4 dwords of out_buf with 0xFFFFFFFF` | prefill output array |
| `0x00463158..0x00463175` | `FUN_0063e510(unit, &scratch, out_buf); return 1` | populate appearance colors and return 1 |

## Verification

```sh
cd tools/emu
.venv/bin/python unit_get_appearance_colors.py --exe /path/to/game.exe --mutation-check
```
