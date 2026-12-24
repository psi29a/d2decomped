# Storm SFile: Allocate .?AUEVENTREC@@ node (`FUN_00418f90`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`00418f90` (82 bytes; cited in docs/research/re/storm-file.md, docs/research/re/stubs.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00418f90` | `sfile_eventrec_new` | 82 bytes (0x00418f90..0x00418fe1), thiscall ECX list, stack (link_mode, extra, flags) (RET 0xc): calls storm_mem_alloc(extra+0xc, 0x7083d8, -2, flags|8), zeroes +0/+4 when non-null, calls FUN_00417c70(ecx=list, node, link_mode, 0) when link_mode!=0, returns node. Verified by `tools/emu/sfile_eventrec_new.py --mutation-check` | not ported |

## `FUN_00418f90` (`sfile_eventrec_new`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00418f90..0x00418fb0` | `storm_mem_alloc(extra+0xc, '.?AUEVENTREC@@', -2, flags|8)` | allocate node |
| `0x00418fb1..0x00418fc7` | `zero [node] and [node+4] when non-null` | initialize links |
| `0x00418fc8..0x00418fe1` | `if link_mode!=0: call 0x417c70(list, node, link_mode, 0)` | insert into list and return node |

## Verification

```sh
cd tools/emu
.venv/bin/python sfile_eventrec_new.py --exe /path/to/game.exe --mutation-check
```
