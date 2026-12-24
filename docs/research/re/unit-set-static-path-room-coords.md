# Collision: Store static-path room coordinates on unit data (`FUN_005536e0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005536e0` (62 bytes; cited in
`docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005536e0` | `unit_set_static_path_room_coords` | 62 bytes (`0x005536e0..0x0055371d`), `__fastcall void(ECX=unit, EDX=room, x, y)`, `RET 8`, one callee (`FUN_00619730`). Stores `x` and `y` at `[unit+0x14]+0x20` and `+0x24`, reads the room's 32-byte coordinate rect into `[ebp-0x20]` via `FUN_00619730(room, &rect)`, and copies `rect+0x10` and `rect+0x14` into `[unit+0x14]+0x18` and `+0x1c`. Verified by `tools/emu/unit_set_static_path_room_coords.py --mutation-check` | not ported |

## `FUN_005536e0` (`unit_set_static_path_room_coords`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005536e0..0x005536fa` | `data=[ecx+0x14]; data[+0x20]=x; data[+0x24]=y` | record static-path target coordinates |
| `0x005536fb..0x00553704` | `FUN_00619730(room, &[ebp-0x20])` | read room bounding rect onto stack |
| `0x00553705..0x0055371d` | `data[+0x18]=rect[+0x10]; data[+0x1c]=rect[+0x14]; ret 8` | store room rect fields into unit data |

## Verification

```sh
cd tools/emu
.venv/bin/python unit_set_static_path_room_coords.py --exe /path/to/game.exe --mutation-check
```
