# Collision: Inactive-list node lookup for a room (`FUN_00541de0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00541de0` (60 bytes; cited in
`docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00541de0` | `inactive_node_find_or_add_for_room` | 60 bytes (`0x00541de0..0x00541e1b`), custom `ESI=room`, stack `(game, create)`, `RET 8`, four callees (`FUN_00619730`, `room_level_id`, `level_act_index`, `inactive_node_find_or_add`). Reads the room's bounding rect into `[ebp-0x20]`, looks up the room's level and zero-extended byte act index, and forwards `(EBX=rect.x, game, act, rect.y, create)` to `inactive_node_find_or_add`, returning its result in `EAX`. Verified by `tools/emu/inactive_node_find_or_add_for_room.py --mutation-check` | not ported |

## `FUN_00541de0` (`inactive_node_find_or_add_for_room`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00541de0..0x00541df0` | `sub esp, 0x20; FUN_00619730(room, &rect)` | fill 32-byte room coordinate rect on stack |
| `0x00541df1..0x00541dfc` | `room_level_id(room) -> level_act_index(level)` | resolve room's act byte in AL |
| `0x00541dfd..0x00541e1b` | `EBX=rect.x; movzx eax, al; inactive_node_find_or_add(game, act, rect.y, create)` | find or insert inactive-list node and return EAX |

## Verification

```sh
cd tools/emu
.venv/bin/python inactive_node_find_or_add_for_room.py --exe /path/to/game.exe --mutation-check
```
