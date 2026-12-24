# Storm SCMD: Node deleting destructor (`FUN_006c4520`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`006c4520` (81 bytes; cited in docs/research/re/storm-cmd.md, docs/research/re/stubs.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006c4520` | `scmd_node_deleting_dtor` | 81 bytes (0x006c4520..0x006c4570), thiscall ECX node, stack flags (RET 4): unlinks intrusive Storm list node when [node]!=0, zeroes +0/+4, frees via FUN_00412650(node, 'delete', -1, 0) when flags&1, returns node. Verified by `tools/emu/scmd_node_deleting_dtor.py --mutation-check` | not ported |

## `FUN_006c4520` (`scmd_node_deleting_dtor`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006c4520..0x006c4554` | `unlink [esi]/[esi+4] and zero both links` | detach node from intrusive list |
| `0x006c4555..0x006c4569` | `test byte [ebp+8], 1 -> call 0x412650` | conditional Storm free |
| `0x006c456a..0x006c4570` | `mov eax, esi; ret 4` | return this |

## Verification

```sh
cd tools/emu
.venv/bin/python scmd_node_deleting_dtor.py --exe /path/to/game.exe --mutation-check
```
