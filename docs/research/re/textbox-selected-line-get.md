# D2WIN: Textbox selected line getter (`FUN_004fb990`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004fb990` (51 bytes; cited in
`docs/research/re/chatdlg.md` and `docs/research/re/frontend-mainmenus.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fb990` | `textbox_selected_line_get` | 51 bytes (`0x004fb990..0x004fb9c2`), fastcall `ECX` textbox pointer, plain `RET`: aborts with assert line `0x256` if `ecx == 0` or `0x257` if `[ecx] != 4`, otherwise returns `[ecx+0x60]`. Verified by `tools/emu/textbox_selected_line_get.py --mutation-check` | not ported |

## `FUN_004fb990` (`textbox_selected_line_get`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004fb990..0x004fb9b2` | `test ecx, ecx; jne ...` else assert line `0x256` and exit `-1` | non-null widget check |
| `0x004fb9b3..0x004fb9be` | `cmp dword [ecx], 4; je ...; push 0x257; jmp ...` | require widget type 4 (textbox) |
| `0x004fb9bf..0x004fb9c2` | `mov eax, [ecx+0x60]; ret` | return selected line (`+0x60`) |

## Verification

```sh
cd tools/emu
.venv/bin/python textbox_selected_line_get.py --exe /path/to/game.exe --mutation-check
```
