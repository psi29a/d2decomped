# Storm: pool node allocation and link (`FUN_0041eed0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0041eed0` (77 bytes; cited in
`docs/research/re/storm-file.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041eed0` | `storm_pool_node_alloc` | 77 bytes (`0x0041eed0..0x0041ef1c`), `__thiscall void*(ECX=pool, stack0=link)`, `RET 4`. Reuses `esi = [pool+0x3058]` when signed `> 0`; otherwise allocates `pool + 8 + [pool+0x3068] * 0x18` and increments `[pool+0x3068]`. Links the node via `slist_link_3(pool+0x305c, node, link, 0)` (`FUN_0041ed90`), zeroes `[node+0x10]` and `[node+0x14]`, and returns `node`. Verified by `tools/emu/storm_pool_node_alloc.py --mutation-check` | not ported |

## `FUN_0041eed0` (`storm_pool_node_alloc`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0041eed0..0x0041eef5` | if `s32([ecx+0x3058]) <= 0`: `esi = ecx + 8 + idx*0x18; [ecx+0x3068] = idx + 1` | take recycled node or bump-allocate next `0x18`-byte slot |
| `0x0041eef6..0x0041ef07` | `FUN_0041ed90(ecx + 0x305c, esi, link, 0)` | link node into pool list |
| `0x0041ef08..0x0041ef1c` | `[esi+0x10]=0; [esi+0x14]=0; return esi` | clear payload fields and return node |

## Verification

```sh
cd tools/emu
.venv/bin/python storm_pool_node_alloc.py --exe /path/to/game.exe --mutation-check
```
