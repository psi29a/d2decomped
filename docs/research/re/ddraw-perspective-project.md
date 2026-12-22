# SRC: fixed-point perspective point projection — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0050de10` (236 bytes; cited in `video-drivers.md`
and `docs/design/rendering.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050de10` | `ddraw_perspective_project` | 236 bytes (`0x0050de10..0x0050defb`), fastcall `RET 0x10`, no calls. Takes world `(x, y)` in `(ECX, EDX)`, unused word at `[EBP+0x8]`, output pointers at `[EBP+0xc]` and `[EBP+0x10]`, and scale mode at `[EBP+0x14]`. Subtracts camera `(DAT_00880b60, DAT_00880b68)`, rotates and scales via the `0x2000`-entry int32 lookup table at `DAT_00880b6c` and screen size `(DAT_007c9138, DAT_007c913c)`, writes projected `(out_x, out_y)`, and stores the scaled perspective factor (`0x4cc` for non-zero mode, `0x466` for zero mode, shifted right by 10) into `DAT_00880b64`. Verified by `tools/emu/ddraw_perspective_project.py --mutation-check` | not ported |

## `FUN_0050de10` (`ddraw_perspective_project`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0050de10..0x0050de38` | `SUB ECX,[0x880b60]` / `SUB EAX,[0x880b68]` / `*24 >> 16` on both axes | camera-relative delta scaled by `24 / 65536` |
| `0x0050de39..0x0050de92` | `IMUL 0x2d4`, LUT index `(ebx - 0x1000) & 0x1fff`, `*out_x = ((diff * lut1 * 0x2d4) >> 20) + trunc_div(W, 2)` | compute and store projected X |
| `0x0050de93..0x0050dec0` | `esi = (lut1 * edi) >> 20`, `*out_y = trunc_div(H, 2) + esi - 16` | compute and store projected Y |
| `0x0050dec1..0x0050defb` | second LUT index `(ebx - 0xf80) & 0x1fff`, `scale = esi - (((edi + 0x37400) * lut2) >> 20)`, multiply by `0x4cc` or `0x466`, `>> 10` into `DAT_00880b64`, `RET 0x10` | compute and store perspective scale |

## Verification

```sh
cd tools/emu
.venv/bin/python ddraw_perspective_project.py --exe /path/to/game.exe --mutation-check
```
