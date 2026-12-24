# OpenGL cache slot allocator (`FUN_0050f820`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0050f820` (65 bytes; cited in `docs/research/re/replaced.tsv` and `docs/research/re/video-drivers.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050f820` | `gl_cache_alloc_slot_or_die` | 65 bytes (`0x0050f820..0x0050f860`), `__thiscall` (`ECX = cache`), plain `RET`. Attempts to obtain a free slot via `FUN_0050f5f0(eax=cache)`; on 0, evicts via `FUN_0050f6d0(ecx=cache)` and retries `FUN_0050f5f0(eax=cache)`. If still 0, logs internal error line `0x8b` via `FUN_00408090` / `FUN_00408a60` and exits with `-1` via `FUN_00681e09`. Verified by `tools/emu/gl_cache_alloc_slot_or_die.py --mutation-check` | replaced (d2d renderer) |

## `FUN_0050f820` (`gl_cache_alloc_slot_or_die`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0050f820..0x0050f82d` | `eax = esi = ecx; call FUN_0050f5f0; test eax, eax; jne done` | fast path: return free slot if available |
| `0x0050f82e..0x0050f83f` | `call FUN_0050f6d0(ecx=esi); call FUN_0050f5f0(eax=esi); test eax, eax; jne done` | evict and retry slot allocation |
| `0x0050f840..0x0050f860` | `FUN_00408090(0x8b); FUN_00408a60(0x6cc837, eax, 0x8b); FUN_00681e09(-1)` | fatal internal error if cache still exhausted |

## Verification

```sh
cd tools/emu
.venv/bin/python gl_cache_alloc_slot_or_die.py --exe /path/to/game.exe --mutation-check
```
