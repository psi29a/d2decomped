# Glide driver: Release subtile slot (`FUN_0050f1b0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`0050f1b0` (81 bytes; cited in docs/research/re/replaced.tsv, docs/research/re/video-drivers.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050f1b0` | `glide_subtile_slot_release` | 81 bytes (0x0050f1b0..0x0050f200), fastcall ECX pool, EDX key, plain RET: returns immediately when [pool+8]==0; calls FUN_0050efe0(eax=key, edx=pool); decrements [pool+8] on each nonzero-count path (both found and lookup-miss cases); when found, clears owner 16-bit +4 and [node+8] and appends node to free list +0x14/+0x18. Verified by `tools/emu/glide_subtile_slot_release.py --mutation-check` | not ported |

## `FUN_0050f1b0` (`glide_subtile_slot_release`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0050f1b0..0x0050f1b9` | `cmp [esi+8], 0; je ret` | early exit when active count is 0 |
| `0x0050f1bb..0x0050f1c4` | `call 0x50efe0(eax=edx, edx=esi)` | look up slot node |
| `0x0050f1c6..0x0050f1d3` | `mov word [ecx+4], 0; mov dword [eax+8], 0` | clear owner back-link when found |
| `0x0050f1da..0x0050f1ff` | `link at [esi+0x14]/[esi+0x18]; add [esi+8], -1` | append to free list when found; dec count on both lookup outcomes |

## Verification

```sh
cd tools/emu
.venv/bin/python glide_subtile_slot_release.py --exe /path/to/game.exe --mutation-check
```
