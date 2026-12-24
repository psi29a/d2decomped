# D2Win: textbox set column value (`FUN_004fbcd0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004fbcd0` (72 bytes; cited in `docs/research/re/frontend-text-box.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fbcd0` | `textbox_set_column_value` | 72 bytes (0x004fbcd0..0x004fbd17), __fastcall void(ECX=box, EDX=col, val), RET 4. Asserts box!=NULL (0x2fc), box->kind==4 (0x2fd), and s32(col)>=0 (0x2ff); stores val at [box + col*4 + 0x7c]. Verified by tools/emu/textbox_set_column_value.py --mutation-check | not ported |

## `FUN_004fbcd0` (`textbox_set_column_value`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004fbcd0..0x004fbd01` | `assert(box != 0, 0x2fc); assert([box] == 4, 0x2fd)` | validate kind-4 textbox pointer |
| `0x004fbd02..0x004fbd0c` | `assert(s32(col) >= 0, 0x2ff)` | reject negative column index |
| `0x004fbd0d..0x004fbd17` | `mov [ecx + edx*4 + 0x7c], val; ret 4` | store per-column dword |

## Verification

```sh
cd tools/emu
.venv/bin/python textbox_set_column_value.py --exe /path/to/game.exe --mutation-check
```
