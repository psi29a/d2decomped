# SOURCE: Count linked lines minus one in a type-4 frontend text box (`FUN_004fbd20`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004fbd20` (71 bytes; cited in docs/research/re/frontend-text-box.md:82).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fbd20` | `frontend_textbox_line_count_minus1` | 71 bytes (0x004fbd20..0x004fbd66), fastcall (ECX box, ret). Fatal-asserts line 0x309 if box == 0 and 0x30a if [box] != 4. Walks [box+0x48] via [node+0x1c] and returns the number of non-null next links (max(0, count - 1)). Verified by `tools/emu/frontend_textbox_line_count_minus1.py --mutation-check` | not ported |

## Verification

```sh
cd tools/emu
.venv/bin/python frontend_textbox_line_count_minus1.py --exe /path/to/game.exe --mutation-check
```
