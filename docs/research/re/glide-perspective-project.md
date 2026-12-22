# SRC: Glide perspective projection (`FUN_0050dd60`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0050dd60` (176 bytes, `SRC/SRC/?`; cited in
`docs/design/rendering.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050dd60` | `glide_perspective_project` | 176 bytes (`0x0050dd60..0x0050de0f`), fastcall (`ECX=x`, `EDX=y`, stack `z`, `out_x`, `out_y`), `RET 0xc`, leaf. Subtracts camera globals `DAT_00880b60` and `DAT_00880b68`, scales `dx`/`dy` by `24 >> 16`, combines with `z * 0x4cc` to index the 8192-entry table at `DAT_00880b6c` via `((d >> 20) - 0x1000) & 0x1fff`, and writes `*out_x = ((c - a) * scale * 0x2d4 >> 20) + screen_w / 2` and `*out_y = (((z * 0x4cc * 0x376 - ((c + a) * 0x2d4 << 9)) >> 10) * scale >> 20) + screen_h / 2 - 0x20` using `DAT_007c9138` and `DAT_007c913c`. Verified by `tools/emu/glide_perspective_project.py --mutation-check` | not ported |

## `FUN_0050dd60` (`glide_perspective_project`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0050dd60..0x0050dd9b` | subtract `DAT_00880b60`/`DAT_00880b68`; compute `a = (dx*24)>>16`, `c = (dy*24)>>16`, `esi = z*0x4cc`, `edi = (c+a)*0x2d4` | camera-relative isometric transform |
| `0x0050dd9c..0x0050ddcf` | `edx = (edi*0x376 + (esi<<9)) >> 20`; load `scale = table[(edx - 0x1000) & 0x1fff]` | depth reciprocal table lookup |
| `0x0050ddd0..0x0050de0f` | compute `out_x` with `DAT_007c9138 / 2`, compute `out_y` with `DAT_007c913c / 2 - 0x20`; `RET 0xc` | project and store screen coordinates |

## Verification

```sh
cd tools/emu
.venv/bin/python glide_perspective_project.py --exe /path/to/game.exe --mutation-check
```
