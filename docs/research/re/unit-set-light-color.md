# Units: set player/monster light colour (`FUN_004609a0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004609a0` (79 bytes; cited in
`docs/research/re/unit-player-trace.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004609a0` | `unit_set_light_color` | 79 bytes (`0x004609a0..0x004609ee`), `void __fastcall(void *unit, uint32_t rgb)`. Returns immediately if `unit == NULL`, `unit->type` is not `0` or `1`, or `[unit+0x64]` is `NULL`. Unpacks `rgb` as `(R, G, B)` or `(0xff, 0xff, 0xff)` when `rgb == 0` and calls `FUN_00474390`. Verified by `tools/emu/unit_set_light_color.py --mutation-check` | not ported |

## `FUN_004609a0` (`unit_set_light_color`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004609a0..0x004609bc` | null, type (`0`/`1`), and `[unit+0x64]` guards | skip non-lit/non-actor units |
| `0x004609bd..0x004609d8` | default `0xff` or shift `rgb` by 16/8/0 | unpack RGB components |
| `0x004609d9..0x004609ee` | `push b; push g; mov dl, al; mov ecx, esi; call 0x474390; ret` | apply light colour |

## Verification

```sh
cd tools/emu
.venv/bin/python unit_set_light_color.py --exe /path/to/game.exe --mutation-check
```
