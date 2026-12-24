# Storm SFile: Allocate .?AUREQUEST@@ node (`FUN_00419630`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`00419630` (82 bytes; cited in docs/research/re/storm-file.md, docs/research/re/stubs.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00419630` | `sfile_request_new` | 82 bytes (0x00419630..0x00419681), thiscall ECX list, stack (link_mode, extra, flags) (RET 0xc): calls storm_mem_alloc(extra+0x44, 0x7083f0, -2, flags|8), zeroes +0/+4 when non-null, calls FUN_00417a70(ecx=list, node, link_mode, 0) when link_mode!=0, returns node. Verified by `tools/emu/sfile_request_new.py --mutation-check` | not ported |

## `FUN_00419630` (`sfile_request_new`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00419630..0x00419650` | `storm_mem_alloc(extra+0x44, '.?AUREQUEST@@', -2, flags|8)` | allocate node |
| `0x00419651..0x00419667` | `zero [node] and [node+4] when non-null` | initialize links |
| `0x00419668..0x00419681` | `if link_mode!=0: call 0x417a70(list, node, link_mode, 0)` | insert into list and return node |

## Verification

```sh
cd tools/emu
.venv/bin/python sfile_request_new.py --exe /path/to/game.exe --mutation-check
```
