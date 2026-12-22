# D2WIN: Textbox +0x58 top-row getter (`FUN_004fb950`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004fb950` (51 bytes; cited in
`docs/research/re/chatdlg.md` and `docs/research/re/frontend-mainmenus.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fb950` | `textbox_top_row_58_get` | 51 bytes (`0x004fb950..0x004fb982`), fastcall `ECX` textbox pointer, plain `RET`: aborts with assert line `0x24a` if `ecx == 0` or `0x24b` if `[ecx] != 4`, otherwise returns `[ecx+0x58]` (top-row index; `+0x54` is the line count). Verified by `tools/emu/textbox_line_count_58_get.py --mutation-check` | not ported |

## `FUN_004fb950` (`textbox_top_row_58_get`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004fb950..0x004fb972` | `test ecx, ecx; jne ...` else assert line `0x24a` and exit `-1` | non-null widget check |
| `0x004fb973..0x004fb97e` | `cmp dword [ecx], 4; je ...; push 0x24b; jmp ...` | require widget type 4 (textbox) |
| `0x004fb97f..0x004fb982` | `mov eax, [ecx+0x58]; ret` | return `+0x58` field (top-row index) |

## Verification

```sh
cd tools/emu
.venv/bin/python textbox_line_count_58_get.py --exe /path/to/game.exe --mutation-check
```
