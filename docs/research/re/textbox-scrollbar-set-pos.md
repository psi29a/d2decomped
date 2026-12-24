# UI: Text-box scrollbar position setter (`FUN_004fc660`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004fc660` (58 bytes; cited in
`docs/research/re/char-select.md` and `docs/research/re/frontend-text-box.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fc660` | `textbox_scrollbar_set_pos` | 58 bytes (`0x004fc660..0x004fc699`), `__fastcall int(ECX=box, EDX=pos)`, tail-jump to `scrollbar_set_pos` (`0x00507f60`). Asserts `box != NULL` (line `0x596`) and `[box] == 4` (line `0x597`) via `FUN_00408090` / `FUN_00408a60` / `FUN_00681e09(-1)`. On valid type-4 box, loads `ECX = [box+0x90]` and tail-jumps to `scrollbar_set_pos(ECX, EDX=pos)`. Verified by `tools/emu/textbox_scrollbar_set_pos.py --mutation-check` | not ported |

## `FUN_004fc660` (`textbox_scrollbar_set_pos`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004fc660..0x004fc682` | `test ecx, ecx`; assert line `0x596` and `exit(-1)` | require non-null text-box widget |
| `0x004fc683..0x004fc68e` | `cmp dword ptr [ecx], 4`; assert line `0x597` | require widget type tag `4` |
| `0x004fc68f..0x004fc699` | `mov ecx, [ecx+0x90]; jmp 0x507f60` | tail-call `scrollbar_set_pos` on child scrollbar |

## Verification

```sh
cd tools/emu
.venv/bin/python textbox_scrollbar_set_pos.py --exe /path/to/game.exe --mutation-check
```
