# FRONTEND: Textbox column value setter (`FUN_004fbc80`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004fbc80` (77 bytes; cited in
`docs/research/re/frontend-text-box.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fbc80` | `textbox_column_value_set` | 77 bytes (`0x004fbc80..0x004fbccc`), fastcall (`ECX = box`, `EDX = column`, `[ebp+8] = value`, `ret 4`). Asserts `box != 0` (line `0x2ef`), `[box] == 4` (line `0x2f0`), and `0 <= column < [box+0x64]` (line `0x2f2`), aborting via `FUN_00408a60` + `exit(-1)` on failure; otherwise stores `value` into `[box + column*4 + 0x68]`. Verified by `tools/emu/textbox_column_value_set.py --mutation-check` | not ported |

## `FUN_004fbc80` (`textbox_column_value_set`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004fbc80..0x004fbca5` | if `ecx == 0`: assert line `0x2ef` and `exit(-1)` | null textbox guard |
| `0x004fbca6..0x004fbcb1` | if `[ecx] != 4`: assert line `0x2f0` | control type 4 guard |
| `0x004fbcb2..0x004fbccc` | if `edx < 0` or `edx >= [ecx+0x64]`: assert line `0x2f2`; else `[ecx+edx*4+0x68] = arg0` | bounds-checked column write |

## Verification

```sh
cd tools/emu
.venv/bin/python textbox_column_value_set.py --exe /path/to/game.exe --mutation-check
```
