# SOURCE: SBig little-endian byte export (`FUN_00421cb0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00421cb0` (206 bytes, `SOURCE/SOURCE/?`;
cited in `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00421cb0` | `sbig_to_le_bytes` | 206 bytes (`0x00421cb0..0x00421d7d`), `__stdcall void(void *out_buf, const void *sbig)`, `RET 8`, two callees (`sbig_bytes_grow_step`, `sbig_bytes_resize`). Iterates over `(sbig.used - sbig.offset) * 4` little-endian byte positions, shifting word `sbig.data[offset + (i>>2)]` right by `(i&3)*8`. Skips trailing zero bytes once `shifted == 0` in the final word, otherwise grows `out_buf` (rounding `len+1` up to `out_buf.step` or `sbig_bytes_grow_step` when zero, then `sbig_bytes_resize`) and appends `shifted & 0xff`. Verified by `tools/emu/sbig_to_le_bytes.py --mutation-check` | not ported |

## `FUN_00421cb0` (`sbig_to_le_bytes`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00421cb0..0x00421cd4` | compute `words = sbig[+4] - sbig[+0x10]`, `total = words * 4`; exit if `<= 0` | empty check |
| `0x00421cd5..0x00421d08` | extract word at `offset + (i>>2)`, logical right-shift by `(i&3)*8`; skip if zero in final word | extract LE byte, trim trailing zeros |
| `0x00421d09..0x00421d7d` | grow `out_buf` via `sbig_bytes_grow_step`/`sbig_bytes_resize` if `len+1 > cap`, append byte, increment `len`; `RET 8` | append byte to buffer |

## Verification

```sh
cd tools/emu
.venv/bin/python sbig_to_le_bytes.py --exe /path/to/game.exe --mutation-check
```
