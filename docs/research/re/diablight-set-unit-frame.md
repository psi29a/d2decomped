# SKILLS: DiabLight unit animation frame setup (`FUN_004e1970`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004e1970` (170 bytes; cited in
`docs/research/re/skill-functions.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004e1970` | `diablight_set_unit_frame` | 170 bytes (`0x004e1970..0x004e1a19`), fastcall (`ECX=skill_rec`, `EDX=unit`), plain `RET`, one callee (`unit_set_frame`). For non-monster units (`[unit+0] != 1`), calls `unit_set_frame(unit, 8)` and stores `[unit+0x48] = 0x500`. For monsters, looks up the `MonStats2` row via `[unit+4]` and reads `v = u8[row+0x109]`: when `u8[skill_rec+0x11] == 0xe`, calls `unit_set_frame(unit, v - 1)` and writes `[unit+0x48] = (v + 1) << 8`; otherwise writes `[unit+0x44] = (v << 8) - 0x100`. Verified by `tools/emu/diablight_set_unit_frame.py --mutation-check` | not ported |

## `FUN_004e1970` (`diablight_set_unit_frame`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004e1970..0x004e1985` | guard `unit != 0` and `[unit+0] == 1`; branch to `0x4e1a09` otherwise | dispatch monster vs non-monster |
| `0x004e1986..0x004e19c8` | index `MonStats` (`0x1a8`) -> `s16 +0x18` -> `MonStats2` (`0x134`); return on bounds fail | resolve MonStats2 row |
| `0x004e19c9..0x004e1a08` | branch on `u8[skill_rec+0x11] == 0xe`: call `unit_set_frame(unit, v-1)` + `[unit+0x48]=(v+1)<<8`, else `[unit+0x44]=(v<<8)-0x100` | set monster cast frame/length |
| `0x004e1a09..0x004e1a19` | `CALL unit_set_frame(unit, 8)`; `[unit+0x48] = 0x500`; `RET` | fallback for non-monster units |

## Verification

```sh
cd tools/emu
.venv/bin/python diablight_set_unit_frame.py --exe /path/to/game.exe --mutation-check
```
