# STORM: PKWARE 256-entry decode table builder (`FUN_006b06f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006b06f0` (58 bytes; cited in
`docs/research/re/storm-file.md` and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b06f0` | `pkware_fill_decode_table` | 58 bytes (`0x006b06f0..0x006b0729`), `__cdecl void(count, lengths, codes, out_table)`, `RET`, leaf function. For `i = count - 1` down to `0` (returning immediately when `count - 1` is negative (`count <= 0` except `count == INT_MIN`, where `count - 1` wraps to `INT_MAX` and the sign jump is not taken)), sets `step = 1 << lengths[i]` and fills `out_table[codes[i] + k * step] = i` for each index `< 0x100`. Verified by `tools/emu/pkware_fill_decode_table.py --mutation-check` | replaced (StormLib) |

## `FUN_006b06f0` (`pkware_fill_decode_table`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006b06f0..0x006b06fa` | `ebx = count - 1; js ret` | guard negative `count - 1` (all non-positive counts except `INT_MIN` wrap) |
| `0x006b06fb..0x006b0729` | outer `ebx` down to `0`; inner `out[idx] = bl; idx += 1 << len[ebx]` while `< 0x100` | populate 256-entry lookup table in reverse symbol order |

## Verification

```sh
cd tools/emu
.venv/bin/python pkware_fill_decode_table.py --exe /path/to/game.exe --mutation-check
```
