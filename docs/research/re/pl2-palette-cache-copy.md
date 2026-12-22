# GFX: PL2 palette cache copier (`FUN_004f8e40`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004f8e40` (66 bytes; cited in
`names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004f8e40` | `pl2_palette_cache_copy` | 66 bytes (`0x004f8e40..0x004f8e81`), fastcall (`ECX=src`), plain `RET`, leaf function. Copies `0x48` dwords (`288` bytes) from `ECX` into `0x7d5458` and stores `0x7d5458` into `[0x7d5578]`. Then iterates the `49` table pointers at `0x7d5464..0x7d5524` (`src+0x0c .. src+0xcc`) and copies `0x40` dwords (`256` bytes) from each into consecutive `0x100`-byte slots starting at `0x7d2348` (`0x3100` bytes total). Verified by `tools/emu/pl2_palette_cache_copy.py --mutation-check` | not ported |

## `FUN_004f8e40` (`pl2_palette_cache_copy`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004f8e40..0x004f8e59` | `REP MOVSD` (`0x48` dwords) from `ECX` to `0x7d5458`; store `0x7d5458` at `[0x7d5578]` | copy PL2 descriptor and publish cache pointer |
| `0x004f8e5a..0x004f8e81` | loop `eax = 0x7d5464..0x7d5528` (+4): `REP MOVSD` `0x40` dwords from `[eax]` to `0x7d2348 + 0x100*i` | flatten 49 x 256B lookup tables into cache |

## Verification

```sh
cd tools/emu
.venv/bin/python pl2_palette_cache_copy.py --exe /path/to/game.exe --mutation-check
```
