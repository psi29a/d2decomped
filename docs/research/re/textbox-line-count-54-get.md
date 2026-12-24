# D2WIN: Textbox +0x54 line count getter (`FUN_004fb910`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004fb910` (51 bytes; cited in
`docs/research/re/frontend-text-box.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fb910` | `textbox_line_count_54_get` | 51 bytes (`0x004fb910..0x004fb942`), fastcall `ECX` textbox pointer, plain `RET`: aborts with assert line `0x23e` if `ecx == 0` or `0x23f` if `[ecx] != 4`, otherwise returns `[ecx+0x54]`. Verified by `tools/emu/textbox_line_count_54_get.py --mutation-check` | not ported |

## `FUN_004fb910` (`textbox_line_count_54_get`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004fb910..0x004fb932` | `test ecx, ecx; jne ...` else assert line `0x23e` and exit `-1` | non-null widget check |
| `0x004fb933..0x004fb93e` | `cmp dword [ecx], 4; je ...; push 0x23f; jmp ...` | require widget type 4 (textbox) |
| `0x004fb93f..0x004fb942` | `mov eax, [ecx+0x54]; ret` | return `+0x54` field |

## Verification

```sh
cd tools/emu
.venv/bin/python textbox_line_count_54_get.py --exe /path/to/game.exe --mutation-check
```
