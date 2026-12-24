# STORM: TSList next node or head (`FUN_0052e530`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052e530` (55 bytes; cited in
`docs/research/re/net-join.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052e530` | `tslist_node_next_or_head` | 55 bytes (`0x0052e530..0x0052e566`), `__thiscall u32(ECX=list, u32 node)`, `RET 4`, no callees. Reads `[node + [list] + 4]` when `node != 0` or `[list + 8]` when `node == 0`, then branchlessly masks the value to `0` whenever its signed 32-bit value is `<= 0`. Verified by `tools/emu/tslist_node_next_or_head.py --mutation-check` | not ported (orphan) |

## `FUN_0052e530` (`tslist_node_next_or_head`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052e530..0x0052e550` | if `node != 0`: load `[node + [list] + 4]`, clamp `<= 0` to `0` | advance from current node |
| `0x0052e551..0x0052e566` | else: load `[list + 8]`, clamp `<= 0` to `0`; `ret 4` | read list head sentinel |

## Verification

```sh
cd tools/emu
.venv/bin/python tslist_node_next_or_head.py --exe /path/to/game.exe --mutation-check
```
