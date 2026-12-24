# Hash table: Lock and lookup (`FUN_0052e710`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`0052e710` (82 bytes; cited in docs/research/re/net-join.md, docs/research/re/stubs.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052e710` | `hash_table_lock_lookup` | 82 bytes (0x0052e710..0x0052e761), thiscall ECX table, stack (key, out_locked, flag) (RET 0xc): enters CS at table+0x50, sets *out_locked to 1 (flag!=0) or -1 (flag==0), calls hash_table_lookup(table, key, table+0x44); on miss leaves CS and zeroes *out_locked; returns entry. Verified by `tools/emu/hash_table_lock_lookup.py --mutation-check` | not ported |

## `FUN_0052e710` (`hash_table_lock_lookup`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052e710..0x0052e73b` | `EnterCriticalSection(esi+0x50); *out_locked = flag ? 1 : -1` | lock table and record mode |
| `0x0052e73d..0x0052e746` | `call hash_table_lookup(esi, key, esi+0x44)` | look up entry |
| `0x0052e748..0x0052e761` | `on miss: LeaveCriticalSection(esi+0x50); *out_locked=0; ret 0xc` | unlock on miss and return |

## Verification

```sh
cd tools/emu
.venv/bin/python hash_table_lock_lookup.py --exe /path/to/game.exe --mutation-check
```
