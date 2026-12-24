# STORM: GIF LZW code table clear (`FUN_006c6330`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006c6330` (58 bytes; cited in
`docs/research/re/storm-bmp.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006c6330` | `gif_lzw_table_clear` | 58 bytes (`0x006c6330..0x006c6369`), custom register convention (`ESI=state`, stack `output_ptr`), `RET 4`, two callees (`FUN_0041d300`, `FUN_006c5a90`). Zeroes `0x4e2c` bytes at `[state+0x28]` via `FUN_0041d300`, sets `[state+0x24] = [state+0x1c] + 2`, emits clear code `[state+0x1c]` via `FUN_006c5a90(EAX=clear, ECX=output_ptr, EDX=state)`, and resets `[state+0] = [state+8]` and `[state+4] = (1 << [state+8]) - 1`. Verified by `tools/emu/gif_lzw_table_clear.py --mutation-check` | not ported |

## `FUN_006c6330` (`gif_lzw_table_clear`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006c6330..0x006c6340` | `FUN_0041d300([esi+0x28], 0x4e2c)` | zero LZW hash/code table |
| `0x006c6341..0x006c6353` | `[esi+0x24] = [esi+0x1c] + 2`; `FUN_006c5a90(clear, output_ptr, esi)` | reset next free code and send clear code |
| `0x006c6354..0x006c6369` | `[esi] = bits`; `[esi+4] = (1 << bits) - 1`; `ret 4` | restore initial code bit width and max code |

## Verification

```sh
cd tools/emu
.venv/bin/python gif_lzw_table_clear.py --exe /path/to/game.exe --mutation-check
```
