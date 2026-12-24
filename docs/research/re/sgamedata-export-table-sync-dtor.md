# STORM: SGAMEDATA export table sync destructor (`FUN_00451220`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00451220` (55 bytes; cited in
`docs/research/re/net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00451220` | `sgamedata_export_table_sync_dtor` | 55 bytes (`0x00451220..0x00451256`), `__thiscall void*(ECX=this, u32 flags)`, `RET 4` (vtable `0x6d5e98` slot 2). Calls `DeleteCriticalSection(this + 0x50)` via IAT `0x6cc1fc`, calls `FUN_00450760(this)`, and if `(flags & 1) != 0` and `this != 0` frees via `FUN_00412650(this, 0x6cc824, -1, 0)` (tag `"delete"`). Returns `this`. Verified by `tools/emu/sgamedata_export_table_sync_dtor.py --mutation-check` | not ported |

## `FUN_00451220` (`sgamedata_export_table_sync_dtor`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00451220..0x00451236` | `DeleteCriticalSection(this+0x50)`; `FUN_00450760(this)` | destroy critical section and base table |
| `0x00451237..0x00451256` | if `(flags & 1)` and `this != 0`: `FUN_00412650(this, "delete", -1, 0)`; return `this` | optional scalar delete and return |

## Verification

```sh
cd tools/emu
.venv/bin/python sgamedata_export_table_sync_dtor.py --exe /path/to/game.exe --mutation-check
```
