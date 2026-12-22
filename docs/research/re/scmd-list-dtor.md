# Storm SCMD: List template destructor (`FUN_006c4430`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006c4430` (60 bytes; cited in
`docs/research/re/storm-cmd.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006c4430` | `scmd_list_dtor` | 60 bytes (`0x006c4430..0x006c446b`), `__thiscall void(ECX=list)`, `RET`, one callee (`FUN_006c43f0`). Calls `FUN_006c43f0(list)` to unlink every node without freeing, then unlinks the embedded terminator link at `list+4` when `[list+4]` is nonzero (decoding negative `[list+8]` via bitwise NOT and non-negative via link-offset adjustment) and zeroes `[list+4..+0xb]`. Verified by `tools/emu/scmd_list_dtor.py --mutation-check` | not ported |

## `FUN_006c4430` (`scmd_list_dtor`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006c4430..0x006c4437` | `FUN_006c43f0(ECX=list)` | unlink all nodes in the list |
| `0x006c4438..0x006c4440` | `lea eax, [esi+4]; test [eax], [eax]; je ret` | skip terminator unlink when link is null |
| `0x006c4441..0x006c446b` | `decode [eax+4], patch neighbor links, zero [eax..eax+7]` | unlink terminator link and clear its pointers |

## Verification

```sh
cd tools/emu
.venv/bin/python scmd_list_dtor.py --exe /path/to/game.exe --mutation-check
```
