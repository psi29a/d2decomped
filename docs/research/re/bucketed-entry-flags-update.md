# Bucketed entry flags update (`FUN_005b1c00`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`005b1c00` (65 bytes; cited in `docs/research/re/frontier-ring.md`, `docs/research/re/stubs.md`, and `tools/emu/bucketed_entry_node_find.py`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005b1c00` | `bucketed_entry_flags_update` | 65 bytes (`0x005b1c00..0x005b1c3e`), fastcall `(ECX=table, EDX=entry)` + stack `(mask, enable)`, `RET 8`. Guards `table != 0`, `entry != 0`, and `[entry] in {0, 1}`; calls `bucketed_entry_node_find(ecx=entry, edx=table)`; when non-null sets `[node+4] \|= mask` if `enable != 0` or `[node+4] &= ~mask` otherwise. Verified by `tools/emu/bucketed_entry_flags_update.py --mutation-check` | not ported |

## `FUN_005b1c00` (`bucketed_entry_flags_update`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005b1c00..0x005b1c19` | guard `table != 0`, `entry != 0`, `[entry] in {0, 1}` | validate arguments and entry kind |
| `0x005b1c1a..0x005b1c24` | `bucketed_entry_node_find(entry, table)`; guard non-null | locate bucketed node |
| `0x005b1c25..0x005b1c3e` | if `[ebp+0xc] != 0` `or [eax+4], mask` else `and [eax+4], ~mask`; `ret 8` | set or clear flag mask |

## Verification

```sh
cd tools/emu
.venv/bin/python bucketed_entry_flags_update.py --exe /path/to/game.exe --mutation-check
```
