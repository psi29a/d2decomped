# Direct3D: 256x256 `(a * b) / 255` table builder (`FUN_006b96c0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006b96c0` (76 bytes; cited in
`docs/research/re/video-drivers.md`, `docs/research/re/smack-vertex-color.md`, and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b96c0` | `d3d_mul255_table_init` | 76 bytes (`0x006b96c0..0x006b970b`), `void()`, `RET`. Fills the static 65,536-byte table at `0x00971740..0x00981740` with `table[row * 256 + col] = (row * col) // 255` via magic-multiplier signed division (`imul 0x80808081`). Verified by `tools/emu/d3d_mul255_table_init.py --mutation-check` | replaced (own renderer) |

## `FUN_006b96c0` (`d3d_mul255_table_init`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006b96c0..0x006b96d3` | `ebx = 0; edi = 0x971740; ecx = 0; esi = 0` | initialize row counter, row pointer, and running product |
| `0x006b96d4..0x006b96e9` | `imul 0x80808081; ...; mov [edi + ecx], al` | compute `esi / 255` and write table byte |
| `0x006b96ea..0x006b970b` | advance `ecx`, `esi += ebx`, `edi += 0x100`, `ebx += 1` until `0x981740` | loop over the 256 rows and 256 columns |

## Verification

```sh
cd tools/emu
.venv/bin/python d3d_mul255_table_init.py --exe /path/to/game.exe --mutation-check
```
