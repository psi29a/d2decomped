# UI: Belt slot highlight box draw (`FUN_004978d0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004978d0` (73 bytes, `UI/UI/panel.cpp`;
cited in `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004978d0` | `belt_slot_highlight_draw` | 73 bytes (`0x004978d0..0x00497918`), `__usercall void(ESI=colour_idx, uint32_t slot)`, `RET 4`, three callees (`hud_colours_init`, `belt_box_rect`, `gfx_rect_size_draw`). Calls `hud_colours_init()`; returns immediately if `ESI == 2`. Otherwise queries `belt_box_rect(DAT_00722354, DAT_007a5218, &rect, slot)`, reads palette byte `*(uint8_t*)(0x7bef6c + ESI)`, and calls `gfx_rect_size_draw(ECX=rect[0], EDX=rect[2], 0x1d, 0x1d, colour, 0)`. Verified by `tools/emu/belt_slot_highlight_draw.py --mutation-check` | `held_mark` (apps/d2d/items/cursor.cpp): the same 29x29 box over the belt place the held item would take, coloured by `held_place_on_belt` |

## `FUN_004978d0` (`belt_slot_highlight_draw`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004978d0..0x004978df` | call `hud_colours_init()`; return if `ESI == 2` | init HUD palette and skip index 2 |
| `0x004978e0..0x004978f9` | `belt_box_rect(DAT_00722354, DAT_007a5218, &rect, slot)` | compute belt slot rectangle |
| `0x004978fa..0x00497918` | `gfx_rect_size_draw(rect[0], rect[2], 0x1d, 0x1d, byte[0x7bef6c+ESI], 0)`; `RET 4` | draw 29x29 highlight box |

## Verification

```sh
cd tools/emu
.venv/bin/python belt_slot_highlight_draw.py --exe /path/to/game.exe --mutation-check
```
