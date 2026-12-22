# UI: Frontend text draw wrapper with optional width padding (`FUN_00502360`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00502360` (58 bytes; cited in
`docs/research/re/frontend-menu-table.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00502360` | `frontend_text_draw_padded` | 58 bytes (`0x00502360..0x00502399`), `__fastcall int(ECX=text, EDX=coord, a0, a1, flag, a3)`, `RET 0x10`, two callees (`text_width_widest_line` at `0x00501840`, `FUN_00501c30`). When `flag != 0`, computes `pad = text_width_widest_line(EAX=text) + 8`, else `pad = 0`. Calls `FUN_00501c30(ECX=coord, EDX=text, EAX=a1, a0, pad, flag, a3)` and returns its `EAX`. Verified by `tools/emu/frontend_text_draw_padded.py --mutation-check` | not ported |

## `FUN_00502360` (`frontend_text_draw_padded`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00502360..0x0050237c` | if `[ebp+0x10] != 0`: `eax = text_width_widest_line(esi) + 8`, else `0` | optional widest-line width plus 8 px |
| `0x0050237d..0x00502399` | `FUN_00501c30(ECX=edi, EDX=esi, EAX=a1, a0, eax, flag, a3)`; `ret 0x10` | forward swapped registers and computed padding |

## Verification

```sh
cd tools/emu
.venv/bin/python frontend_text_draw_padded.py --exe /path/to/game.exe --mutation-check
```
