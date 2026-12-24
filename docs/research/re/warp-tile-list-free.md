# Collision/Game: Free warp-tile list (`FUN_00555770`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`00555770` (81 bytes; cited in docs/research/re/collision.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00555770` | `warp_tile_list_free` | 81 bytes (0x00555770..0x005557c0), fastcall ECX game, plain RET: asserts line 0x12d (exit -1) when game==0; walks [game+0x1b20] via +0xe4, calls FUN_00555600(ecx=game, edx=node) on each, and zeroes [game+0x1b20]. Verified by `tools/emu/warp_tile_list_free.py --mutation-check` | not ported |

## `FUN_00555770` (`warp_tile_list_free`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00555770..0x00555796` | `test edi, edi; jne ...; assert(0x12d); exit(-1)` | fatal assertion on null game |
| `0x00555797..0x005557b3` | `walk [edi+0x1b20] via [esi+0xe4], call 0x555600` | free each warp-tile node |
| `0x005557b4..0x005557c0` | `mov dword [edi+0x1b20], 0; ret` | zero list head |

## Verification

```sh
cd tools/emu
.venv/bin/python warp_tile_list_free.py --exe /path/to/game.exe --mutation-check
```
