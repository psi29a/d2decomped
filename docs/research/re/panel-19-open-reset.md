# UI: Panel 0x19 open and state reset (`FUN_00489e00`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00489e00` (75 bytes;
cited in `docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00489e00` | `panel_19_open_reset` | 75 bytes (`0x00489e00..0x00489e4a`), `void(void)`, plain `RET`, three callees (`FUN_00455f20`, `unit_each_table_a_object`, `mouse_buttons_reset`). Calls `FUN_00455f20(ECX=0x19, EDX=0, 0)`; returns early when it returns `0`. Otherwise clears `DAT_007bcc50 = 0`, calls `unit_each_table_a_object(0x489da0)`, sets `DAT_007bcbf0 = 0xc`, calls `mouse_buttons_reset()`, and zeroes `DAT_007bce30`, `DAT_007bce34`, `DAT_007bce38`, and `DAT_007bce3c`. Verified by `tools/emu/panel_19_open_reset.py --mutation-check` | not ported |

## `FUN_00489e00` (`panel_19_open_reset`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00489e00..0x00489e11` | `FUN_00455f20(0x19, 0, 0)`; return if zero | open panel 0x19 |
| `0x00489e12..0x00489e30` | zero `0x7bcc50`, `unit_each_table_a_object(0x489da0)`, `0x7bcbf0 = 0xc`, `mouse_buttons_reset()` | walk table A objects and reset mouse |
| `0x00489e31..0x00489e4a` | zero `0x7bce30..0x7bce3c`; `RET` | clear four panel state dwords |

## Verification

```sh
cd tools/emu
.venv/bin/python panel_19_open_reset.py --exe /path/to/game.exe --mutation-check
```
