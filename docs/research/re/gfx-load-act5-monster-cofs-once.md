# GFX: One-shot loader for monster COFs 0x219..0x21b (`FUN_004a30c0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004a30c0` (53 bytes; cited in `docs/research/re/gfx.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004a30c0` | `gfx_load_act5_monster_cofs_once` | 53 bytes (`0x004a30c0..0x004a30f4`), `void()`, `RET`. Returns immediately if `byte [0x7c025e] != 0`. Otherwise sets `byte [0x7c025e] = 1` and invokes `gfx_monster_cofs_load(id, 0)` for `0x219`, `0x21a`, and (tail jump) `0x21b`. Verified by `tools/emu/gfx_load_act5_monster_cofs_once.py --mutation-check` | not ported |

## `FUN_004a30c0` (`gfx_load_act5_monster_cofs_once`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004a30c0..0x004a30d6` | if `byte [0x7c025e] != 0` return; else set to `1` | one-shot guard flag |
| `0x004a30d7..0x004a30f4` | `gfx_monster_cofs_load(0x219, 0)`, `(0x21a, 0)`, tail `(0x21b, 0)` | load COFs for monster ids `0x219..0x21b` |

## Verification

```sh
cd tools/emu
.venv/bin/python gfx_load_act5_monster_cofs_once.py --exe /path/to/game.exe --mutation-check
```
