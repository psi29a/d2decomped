# Frontend UI: Widget scrollbar position (`FUN_004fc620`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004fc620` (58 bytes; cited in
`docs/research/re/char-select.md`, `docs/research/re/frontend-text-box.md`,
and `tools/emu/char_select_scrollbar_nudge.py`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fc620` | `widget_scrollbar_pos` | 58 bytes (`0x004fc620..0x004fc659`), thiscall (`ECX` widget), tail-jumps to `scrollbar_pos` (`0x00507fa0`). Fatal-asserts on null `ECX` (line `0x58c`) or `[ECX] != 4` (line `0x58d`) via `FUN_00408090`/`FUN_00408a60`/`FUN_00681e09(-1)`. Otherwise loads `ECX = [ECX + 0x90]` and tail-calls `scrollbar_pos`. Verified by `tools/emu/widget_scrollbar_pos.py --mutation-check` | not ported |

## `FUN_004fc620` (`widget_scrollbar_pos`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004fc620..0x004fc642` | `test ecx, ecx`; null assert line `0x58c`; `exit(-1)` | null widget guard |
| `0x004fc643..0x004fc64e` | `cmp dword ptr [ecx], 4`; non-4 assert line `0x58d` | widget type tag check (`4` = scrollbar) |
| `0x004fc64f..0x004fc659` | `mov ecx, [ecx + 0x90]; jmp 0x507fa0` | tail-call `scrollbar_pos` on inner handle |

## Verification

```sh
cd tools/emu
.venv/bin/python widget_scrollbar_pos.py --exe /path/to/game.exe --mutation-check
```
