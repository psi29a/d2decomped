# GAME: SCmd portal owner update handler (`FUN_0045e9d0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045e9d0` (96 bytes, `GAME/GAME/SCmd.cpp`;
cited in `docs/research/re/frontier-ring.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045e9d0` | `scmd_portal_owner_update` | 96 bytes (`0x0045e9d0..0x0045ea2f`), `__thiscall (ECX=pkt)`, plain `RET`, three callees (`client_unit_find`, `unit_name_copy`, `roster_set_alt_ids`). Reads `owner_id = [pkt+1]`, `id1 = [pkt+0x15]`, `id2 = [pkt+0x19]`. Looks up `client_unit_find(id1, 2)` and, if non-null, calls `unit_name_copy(unit, pkt+5)`. When `id2 != -1`, looks up `client_unit_find(id2, 2)`, calls `unit_name_copy(unit, pkt+5)` if non-null, and calls `roster_set_alt_ids(owner_id, id1, id2)`. Verified by `tools/emu/scmd_portal_owner_update.py --mutation-check` | not ported |

## `FUN_0045e9d0` (`scmd_portal_owner_update`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045e9d0..0x0045e9fe` | `client_unit_find([pkt+0x15], 2)`; if non-null `unit_name_copy(unit, pkt+5)` | update first portal object's owner name |
| `0x0045e9ff..0x0045ea1d` | if `[pkt+0x19] != -1`: `client_unit_find([pkt+0x19], 2)`; if non-null `unit_name_copy(unit, pkt+5)` | update second portal object's owner name when present |
| `0x0045ea1e..0x0045ea2f` | `roster_set_alt_ids([pkt+1], [pkt+0x15], [pkt+0x19])`; `ret` | record both alt IDs on the owner's roster entry |

## Verification

```sh
cd tools/emu
.venv/bin/python scmd_portal_owner_update.py --exe /path/to/game.exe --mutation-check
```
