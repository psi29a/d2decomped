# PLAYER: C2S object/item op validator (`FUN_00549520`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00549520` (72 bytes, `PLAYER/PLAYER/PlrMsg.cpp`;
cited in `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00549520` | `c2s_validate_object_item_op` | 72 bytes (`0x00549520..0x00549567`), custom register+stack convention (`ESI=game`, `ECX=player`, `EAX=obj_id`, stack `item_id`, `u16 op`), `RET 0x8`, two callees (`unit_walk_to_checked`, `c2s_check_cursor_item`). Validates reach to object `obj_id` (type 2, range `0x32`) via `unit_walk_to_checked`; if nonzero returns that error code. Otherwise dispatches on `u16 op`: `2` returns `0`, `3` delegates to `c2s_check_cursor_item(ECX=game, player, item_id)`, and other values return `2`. Verified by `tools/emu/c2s_validate_object_item_op.py --mutation-check` | not ported |

## `FUN_00549520` (`c2s_validate_object_item_op`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00549520..0x00549537` | `CALL unit_walk_to_checked(ECX=game, EDX=2, EAX=obj_id, EDI=player, 0x32)`; return if nonzero | check object reach within 50 subtiles |
| `0x00549538..0x0054954f` | switch `u16 [ebp+0xc]`: `2 -> 0`, `3 -> 0x549550`, else return `2` | validate operation code |
| `0x00549550..0x00549567` | `CALL c2s_check_cursor_item(ECX=game, player, item_id)`; `RET 0x8` | verify cursor item ownership |

## Verification

```sh
cd tools/emu
.venv/bin/python c2s_validate_object_item_op.py --exe /path/to/game.exe --mutation-check
```
