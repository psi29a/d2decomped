# Server game-table record array free (`FUN_0044fd80`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0044fd80` (66 bytes; cited in `docs/research/re/net-join.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044fd80` | `game_table_records_free` | 66 bytes (`0x0044fd80..0x0044fdc1`), `__thiscall` (`ECX = array {+4 count, +8 records}`), plain `RET`. Iterates `i = 0..count-1` calling `FUN_0044f820(ecx=records + i * 0x1df4)` on each record, then if `records != 0` frees the backing buffer via `FUN_00412650(records, 0x0070f56c, -2, 0)`. Verified by `tools/emu/game_table_records_free.py --mutation-check` | not ported |

## `FUN_0044fd80` (`game_table_records_free`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0044fd80..0x0044fd8a` | `esi = ecx; edi = 0; cmp [esi+4], 0; jbe skip_loop` | skip destruction loop when `count == 0` |
| `0x0044fd8b..0x0044fda8` | loop `edi = 0..count-1`: `call FUN_0044f820([esi+8] + ebx)`; `ebx += 0x1df4` | destroy each `0x1df4`-byte `SGAMEDATA` record |
| `0x0044fda9..0x0044fdc1` | if `[esi+8] != 0`: `call FUN_00412650([esi+8], 0x70f56c, -2, 0)`; `ret` | free record array if non-null |

## Verification

```sh
cd tools/emu
.venv/bin/python game_table_records_free.py --exe /path/to/game.exe --mutation-check
```
