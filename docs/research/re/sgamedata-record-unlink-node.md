# Storm/Net: SGAMEDATA record unlink node (`FUN_0044f890`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0044f890` (72 bytes; cited in `docs/research/re/net-join.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044f890` | `sgamedata_record_unlink_node` | 72 bytes (0x0044f890..0x0044f8d7), __thiscall void(ECX=list, node), RET 4, leaf function. Resolves link = node ? [list]+node : list+4; if next=[link]!=0, decodes prev slot (~prev when prev<0, else prev+(link-[next+4])), updates *prev_slot=next and [next+4]=[link+4], and zeroes [link]/[link+4]. Verified by tools/emu/sgamedata_record_unlink_node.py --mutation-check | not ported |

## `FUN_0044f890` (`sgamedata_record_unlink_node`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0044f890..0x0044f8a2` | `link = node ? ([ecx] + node) : (ecx + 4)` | resolve intrusive link address |
| `0x0044f8a3..0x0044f8bb` | `if ((next=[link])==0) ret; decode prev_slot` | guard unlinked node and decode head/interior prev pointer |
| `0x0044f8bc..0x0044f8d7` | `*prev_slot=next; [next+4]=[link+4]; [link]=[link+4]=0` | splice node out and clear link fields |

## Verification

```sh
cd tools/emu
.venv/bin/python sgamedata_record_unlink_node.py --exe /path/to/game.exe --mutation-check
```
