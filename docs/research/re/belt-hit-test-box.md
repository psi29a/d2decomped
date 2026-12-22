# UI: Belt slot rectangle hit-test (`FUN_004987e0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004987e0` (132 bytes, `UI/UI/panel.cpp`;
cited in `docs/research/re/belt-box-click-handled.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004987e0` | `belt_hit_test_box` | 132 bytes (`0x004987e0..0x00498863`), custom register+stack (`EDI=x`, stack `y`), `RET 0x4`, two callees (`belt_record_copy`, `belt_box_rect`). Copies the active belt record via `belt_record_copy(DAT_00722354, DAT_007a5218, &rec)`, reads `count = u8[rec+4]`, and scans indices `0..count-1` calling `belt_box_rect(belt_id, res_mode, &rect, i)`. Returns the first index whose signed bounds satisfy `left <= x <= right` and `top <= y <= bottom`, or `-1` if none match. Verified by `tools/emu/belt_hit_test_box.py --mutation-check` | not ported |

## `FUN_004987e0` (`belt_hit_test_box`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004987e0..0x00498812` | `CALL belt_record_copy(DAT_00722354, DAT_007a5218, &rec)`; exit `-1` if `u8[rec+4] == 0` | fetch active belt layout |
| `0x00498813..0x0049884f` | loop `esi`: `CALL belt_box_rect(..., &rect, esi)`; test inclusive signed rect bounds | hit-test each belt slot |
| `0x00498850..0x00498863` | return matching `esi` or `-1`; `RET 0x4` | return slot index or miss |

## Verification

```sh
cd tools/emu
.venv/bin/python belt_hit_test_box.py --exe /path/to/game.exe --mutation-check
```
