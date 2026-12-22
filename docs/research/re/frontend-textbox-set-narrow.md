# SOURCE: Widen narrow text into zeroed 0x800-byte stack buffer, call FUN_004fb790 (`FUN_004fcd40`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004fcd40` (73 bytes; cited in docs/research/re/frontend-text-box.md:86).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fcd40` | `frontend_textbox_set_narrow` | 73 bytes (0x004fcd40..0x004fcd88), fastcall (ECX box, EDX narrow_text, stack line, col, ret 8). Zeroes 0x800-byte stack buffer, widens narrow_text via narrow_to_wide(buf, narrow_text, 0x400), and calls FUN_004fb790(box, buf, line, col). Verified by `tools/emu/frontend_textbox_set_narrow.py --mutation-check` | not ported |

## Verification

```sh
cd tools/emu
.venv/bin/python frontend_textbox_set_narrow.py --exe /path/to/game.exe --mutation-check
```
