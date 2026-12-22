# UNIT: remove skill state overlay ranges — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004d9630` (123 bytes, `UNIT/UNIT/PlrSkills.cpp`;
cited in `skills.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004d9630` | `plr_skill_remove_overlays` | 123 bytes (`0x004d9630..0x004d96aa`), fastcall (`ECX=unit`, `EDX=state_id`), plain `RET`, one callee (`FUN_0046f0c0`). Rejects negative `state_id` or `state_id >= [[0x744304]+0xc4]`, indexes the 60-byte row at `[[0x744304]+0xbc] + state_id*60`, and removes each inclusive signed `i16` overlay ID in `[row+2..row+4]` and `[row+6..row+8]` (when `start >= 0`) via `gfx_overlay_remove_row(unit, 0, id)`. Verified by `tools/emu/plr_skill_remove_overlays.py --mutation-check` | not ported |

## `FUN_004d9630` (`plr_skill_remove_overlays`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004d9630..0x004d965c` | bounds check on `EDX` vs `[tbl+0xc4]` / `row = [tbl+0xbc] + EDX*60` / null check | validate `state_id` and compute 60-byte table row pointer |
| `0x004d965d..0x004d9681` | `MOVSX` `[EDI+2]`, `[EDI+4]` / loop `CALL 0x46f0c0` | remove inclusive first overlay range when `start >= 0` |
| `0x004d9682..0x004d96aa` | `MOVSX` `[EDI+6]`, `[EDI+8]` / loop `CALL 0x46f0c0` / `RET` | remove inclusive second overlay range when `start >= 0` |

## Verification

```sh
cd tools/emu
.venv/bin/python plr_skill_remove_overlays.py --exe /path/to/game.exe --mutation-check
```
