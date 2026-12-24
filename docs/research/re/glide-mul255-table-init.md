# Glide: 256x256 `(a * b) / 255` table builder (`FUN_0050db70`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0050db70` (74 bytes; cited in
`docs/research/re/video-drivers.md` and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050db70` | `glide_mul255_table_init` | 74 bytes (`0x0050db70..0x0050dbb9`), `void()`, `RET`. Fills the 65,536-byte table pointed to by `DAT_00880b5c` so that `table[row * 256 + col] = (row * col) // 255` for `0 <= row, col < 256`, using magic-multiplier signed division (`imul 0x80808081`). Verified by `tools/emu/glide_mul255_table_init.py --mutation-check` | replaced (own renderer) |

## `FUN_0050db70` (`glide_mul255_table_init`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0050db70..0x0050db7e` | `ebx = 0; edi = ebx << 8; ecx = 0; esi = 0` | outer row loop (`ebx`) and inner column loop (`ecx`, `esi = row * col`) |
| `0x0050db80..0x0050db9b` | `imul 0x80808081; ...; mov [[0x880b5c] + edi + ecx], al` | compute `esi / 255` and store byte |
| `0x0050db9e..0x0050dbb9` | `ecx += 1; esi += ebx; cmp ecx, 0x100; ...; cmp ebx, 0x100` | advance column and row loops |

## Verification

```sh
cd tools/emu
.venv/bin/python glide_mul255_table_init.py --exe /path/to/game.exe --mutation-check
```
