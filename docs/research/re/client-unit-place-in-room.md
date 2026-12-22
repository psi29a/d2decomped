# Client unit room placement (`FUN_00463bc0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00463bc0` (49 bytes; cited in `docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00463bc0` | `client_unit_place_in_room` | 49 bytes (`0x00463bc0..0x00463bf0`), custom convention (`ESI` = unit, `EDI` = room, `EBX` = y, stack `x`), `RET 4`, three callees (`static_path_init`, `unit_stamp_footprint`, `unit_link_in`). When `ESI != 0`, sets `[ESI+0xc4] |= 0x22`; then invokes stdcall `static_path_init(unit, room, x, y)`, `unit_stamp_footprint(unit, room, x, y)`, and `unit_link_in(unit, room)`, returning `EAX`. Verified by `tools/emu/client_unit_place_in_room.py --mutation-check` | not ported |

## `FUN_00463bc0` (`client_unit_place_in_room`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00463bc0..0x00463bcd` | `test esi, esi`; if non-null `or [esi+0xc4], 0x22` | set unit placement flags |
| `0x00463bce..0x00463bf0` | `static_path_init(u,r,x,y)`; `unit_stamp_footprint(u,r,x,y)`; `unit_link_in(u,r)`; `ret 4` | initialize path, stamp footprint, and link unit into room |

## Verification

```sh
cd tools/emu
.venv/bin/python client_unit_place_in_room.py --exe /path/to/game.exe --mutation-check
```
