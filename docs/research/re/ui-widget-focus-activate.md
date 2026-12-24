# UI: widget focus activation (`FUN_00488e70`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00488e70` (75 bytes; cited in
`docs/research/re/ui-module-frontier.md` and `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00488e70` | `ui_widget_focus_activate` | 75 bytes (`0x00488e70..0x00488eb8`), `__stdcall void(widget)`, `RET 4`. Returns immediately if `FUN_00453a90(5)` or `npc_menu_any_open` (`FUN_004b34a0`) is non-zero. Otherwise, if bit `0x40000000` of `[widget+0x0c]` is clear, calls `FUN_00455f20(5, 0, 0)`. Sets `[widget+0x18] = 1`, `[widget+0x1c] = 0`, and calls `FUN_00420290(widget)`. Verified by `tools/emu/ui_widget_focus_activate.py --mutation-check` | not ported |

## `FUN_00488e70` (`ui_widget_focus_activate`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00488e70..0x00488e89` | `FUN_00453a90(5)`, `FUN_004b34a0()` | abort when panel 5 is active or any NPC menu is open |
| `0x00488e8a..0x00488ea1` | `test [esi+0xc], 0x40000000; jne; FUN_00455f20(5, 0, 0)` | trigger state 5 when flag bit 30 is clear |
| `0x00488ea2..0x00488eb8` | `[esi+0x18]=1; [esi+0x1c]=0; FUN_00420290(esi); ret 4` | mark widget active and notify handler |

## Verification

```sh
cd tools/emu
.venv/bin/python ui_widget_focus_activate.py --exe /path/to/game.exe --mutation-check
```
