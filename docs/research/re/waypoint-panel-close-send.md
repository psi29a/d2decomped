# UI: Send waypoint panel close packet (`FUN_0049c6c0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0049c6c0` (56 bytes; cited in
`docs/research/re/act1-end.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0049c6c0` | `waypoint_panel_close_send` | 56 bytes (`0x0049c6c0..0x0049c6f7`), no arguments, plain `RET`, three callees (`client_player` at `0x00463dd0`, `unit_room` at `0x00620bb0`, `FUN_004786a0`). If `DAT_007bf085` is 0, verifies `client_player()` is non-null and `unit_room(client_player())` is non-null, then sends 9-byte packet `FUN_004786a0(CL=0x49, EDX=DAT_007bf07d, 0)` and sets `DAT_007bf085 = 1`. Verified by `tools/emu/waypoint_panel_close_send.py --mutation-check` | not ported |

## `FUN_0049c6c0` (`waypoint_panel_close_send`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0049c6c0..0x0049c6c8` | `cmp byte ptr [0x7bf085], 0`; `jne 0x49c6f7` | early return if close packet was already sent |
| `0x0049c6c9..0x0049c6e0` | `client_player()`; `unit_room(client_player())` | guard that local player and current room exist |
| `0x0049c6e1..0x0049c6f7` | `FUN_004786a0(0x49, [0x7bf07d], 0)`; `[0x7bf085] = 1` | send waypoint close packet with dest 0 and mark closed |

## Verification

```sh
cd tools/emu
.venv/bin/python waypoint_panel_close_send.py --exe /path/to/game.exe --mutation-check
```
