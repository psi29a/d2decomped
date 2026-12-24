# UI: Menu mouse-click dispatcher (`FUN_0047d7f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0047d7f0` (74 bytes;
cited in `docs/research/re/menu.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047d7f0` | `menu_mouse_click_dispatch` | 74 bytes (`0x0047d7f0..0x0047d839`), `__stdcall void(void *msg)`, `RET 4`, three callees (`FUN_0047d520`, `FUN_0047d670`, `FUN_00420290`). Reads zero-extended 16-bit coordinates `x = *(uint16_t*)(msg+0xc)` and `y = *(uint16_t*)(msg+0xe)`, calls `idx = FUN_0047d520()`, and stores `idx` at `DAT_007bc938` when `idx != 0xffffffff`. Calls `FUN_0047d670(EAX=x, ECX=y)`, sets `DAT_007bc948 = 1`, `[msg+0x18] = 1`, `[msg+0x1c] = 0`, and calls `FUN_00420290(msg)`. Verified by `tools/emu/menu_mouse_click_dispatch.py --mutation-check` | not ported |

## `FUN_0047d7f0` (`menu_mouse_click_dispatch`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0047d7f0..0x0047d80f` | load u16 `[msg+0xc]`/`[msg+0xe]`, call `FUN_0047d520()`; if `EAX != -1` store at `DAT_007bc938` | read coords and update selection index |
| `0x0047d810..0x0047d818` | `FUN_0047d670(EAX=x, ECX=y)` | dispatch click coordinates |
| `0x0047d819..0x0047d839` | set `DAT_007bc948=1`, `[msg+0x18]=1`, `[msg+0x1c]=0`, call `FUN_00420290(msg)`; `RET 4` | mark handled and notify |

## Verification

```sh
cd tools/emu
.venv/bin/python menu_mouse_click_dispatch.py --exe /path/to/game.exe --mutation-check
```
