# Preset-unit critter spawner (`FUN_004667f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004667f0` (48 bytes; cited in `docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004667f0` | `preset_unit_spawn_critter` | 48 bytes (`0x004667f0..0x0046681f`), custom convention (`ECX` = room, `ESI` = preset-unit record), plain `RET`, two callees (`FUN_00619730`, `critter_make`). Queries room bounds into a 0x20-byte stack rect via `FUN_00619730(room, &rect)`, adds `rect.x` (`[ebp-0x20]`) to `[ESI+0x08]` and `rect.y` (`[ebp-0x1c]`) to `[ESI+0x18]`, and calls `critter_make(ECX=[ESI+0x04], EDX=x, stack=(y, [ESI+0x14], [ESI+0x00]))`, returning `EAX`. Verified by `tools/emu/preset_unit_spawn_critter.py --mutation-check` | not ported |

## `FUN_004667f0` (`preset_unit_spawn_critter`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004667f0..0x004667ff` | `sub esp, 0x20`; `FUN_00619730(ECX, &rect)` | fetch room coordinate origin |
| `0x00466800..0x0046681f` | add `rect[0]` to `[ESI+0x08]`, `rect[1]` to `[ESI+0x18]`; call `critter_make` (`0x00466730`); `ret` | spawn critter at world coordinates |

## Verification

```sh
cd tools/emu
.venv/bin/python preset_unit_spawn_critter.py --exe /path/to/game.exe --mutation-check
```
