# Storm SCMD: Allocate .?AUCMDDEF@@ node (`FUN_006c44c0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`006c44c0` (82 bytes; cited in docs/research/re/storm-cmd.md, docs/research/re/stubs.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006c44c0` | `scmd_cmddef_new` | 82 bytes (0x006c44c0..0x006c4511), thiscall ECX list, stack (link_mode, extra, flags) (RET 0xc): calls storm_mem_alloc(extra+0x40, 0x74c47c, -2, flags|8), zeroes +0/+4 when non-null, calls FUN_006c4180(list, node, link_mode, 0) when link_mode!=0, returns node. Verified by `tools/emu/scmd_cmddef_new.py --mutation-check` | not ported |

## `FUN_006c44c0` (`scmd_cmddef_new`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006c44c0..0x006c44e0` | `storm_mem_alloc(extra+0x40, '.?AUCMDDEF@@', -2, flags|8)` | allocate CMDDEF node |
| `0x006c44e1..0x006c44f7` | `zero [node] and [node+4] when non-null` | initialize links |
| `0x006c44f8..0x006c4511` | `if link_mode!=0: call 0x6c4180(list, node, link_mode, 0); ret 0xc` | insert into list and return node |

## Verification

```sh
cd tools/emu
.venv/bin/python scmd_cmddef_new.py --exe /path/to/game.exe --mutation-check
```
