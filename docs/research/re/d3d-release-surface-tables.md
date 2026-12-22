# Direct3D surface tables release (`FUN_006b7250`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006b7250` (68 bytes; cited in `docs/research/re/video-drivers.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b7250` | `d3d_release_surface_tables` | 68 bytes (`0x006b7250..0x006b7293`), no arguments, plain `RET`. Iterates 96 slots (`0x00..0x17c`, stride 4); for each non-null COM object in `DAT_009712d0` and then `DAT_00971150`, invokes `IUnknown::Release` (vtable `+8`) and zeroes the slot. Verified by `tools/emu/d3d_release_surface_tables.py --mutation-check` | replaced (renderer) |

## `FUN_006b7250` (`d3d_release_surface_tables`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006b7250..0x006b726d` | `eax = [esi+0x9712d0]`; if non-null call `[[eax]+8](eax)` and zero slot | release COM surface in primary table |
| `0x006b726e..0x006b7285` | `eax = [esi+0x971150]`; if non-null call `[[eax]+8](eax)` and zero slot | release COM surface in secondary table |
| `0x006b7286..0x006b7293` | `add esi, 4`; `cmp esi, 0x180`; `jl 0x6b7256`; `ret` | repeat across the 96 slots |

## Verification

```sh
cd tools/emu
.venv/bin/python d3d_release_surface_tables.py --exe /path/to/game.exe --mutation-check
```
