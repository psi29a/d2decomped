# VIDEO: Direct3D floor cache slot eviction (owner +0x42) (`FUN_006bb390`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006bb390` (77 bytes; cited in
`docs/research/re/video-drivers.md`, `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006bb390` | `d3d_slot_pool_evict_42` | 77 bytes (`0x006bb390..0x006bb3dc`), thiscall (`ECX = pool`). Returns immediately if `[pool+4] == 0`. Otherwise pops a victim slot via `FUN_006bb1f0(pool)`; if non-null, clears `*(u16*)([slot+4] + 0x42) = 0` and `[slot+4] = 0` when an owner is attached, appends `slot` to the pool free list (`[pool+0x10]` head / `[pool+0x14]` tail, links at `+0x10`/`+0x14`), and decrements `[pool+4]` (also decremented if `FUN_006bb1f0` returns null). Verified by `tools/emu/d3d_slot_pool_evict_42.py --mutation-check` | replaced |

## `FUN_006bb390` (`d3d_slot_pool_evict_42`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006bb390..0x006bb3a1` | if `[esi+4] == 0` return; `eax = FUN_006bb1f0(esi)`; if null jump to dec | pick victim slot |
| `0x006bb3a2..0x006bb3b5` | if `[eax+4] != 0`: `*(u16*)([eax+4]+0x42) = 0`; `[eax+4] = 0` | detach floor owner back-pointer |
| `0x006bb3b6..0x006bb3dc` | append `eax` to `[esi+0x10]/[esi+0x14]` free list; `[esi+4]--` | recycle slot and decrement count |

## Verification

```sh
cd tools/emu
.venv/bin/python d3d_slot_pool_evict_42.py --exe /path/to/game.exe --mutation-check
```
