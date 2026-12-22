# UNIT: State table index-4 callback (`FUN_004d8960`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004d8960` (63 bytes, `UNIT/UNIT/PlrSkills.cpp`;
cited in `docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004d8960` | `state_cb_set_unit_94_98` | 63 bytes (`0x004d8960..0x004d899e`), `__fastcall void(void *unit, uint32_t state_id)`, plain `RET`, three callees (`FUN_006256b0`, `FUN_00625d00`, `unit_set_94_98_wrapper`). Fetches the state stat list via `FUN_006256b0(unit, state_id)`; if non-null, reads stat `0x161` (layer 0) via `FUN_00625d00`. When that value is unsigned `< 6`, reads stat `0x162` (layer 0) and calls `unit_set_94_98_wrapper(unit, stat161, stat162)`. Verified by `tools/emu/state_cb_set_unit_94_98.py --mutation-check` | not ported |

## `FUN_004d8960` (`state_cb_set_unit_94_98`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004d8960..0x004d8970` | `list = FUN_006256b0(unit, state_id)`; return if null | fetch state stat list |
| `0x004d8971..0x004d8985` | `v1 = FUN_00625d00(list, 0x161, 0)`; return if unsigned `v1 >= 6` | read and range-check stat 0x161 |
| `0x004d8986..0x004d899e` | `v2 = FUN_00625d00(list, 0x162, 0)`, `unit_set_94_98_wrapper(unit, v1, v2)`; `RET` | read stat 0x162 and apply |

## Verification

```sh
cd tools/emu
.venv/bin/python state_cb_set_unit_94_98.py --exe /path/to/game.exe --mutation-check
```
