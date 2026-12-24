# UI: Read UTF-16 line (`FUN_0049d310`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0049d310` (84 bytes; cited in
`docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0049d310` | `ui_wide_line_read` | 84 bytes (`0x0049d310..0x0049d366`), custom convention `EBX` max_chars, `EDI` pointer to UTF-16 cursor, stack `dst` (`RET 4`): zeroes `max_chars * 2` bytes at `dst` via `memset` (`0x00681ef0`), then copies UTF-16 units from `*EDI` into `dst` until `0x000a` (`\n`) or `max_chars` units are copied, advancing `*EDI` past the delimiter when stopped on `\n`. Verified by `tools/emu/ui_wide_line_read.py --mutation-check` | not ported |

## `FUN_0049d310` (`ui_wide_line_read`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0049d310..0x0049d326` | `memset(dst, 0, ebx * 2)` (`0x681ef0`) | clear destination buffer |
| `0x0049d327..0x0049d350` | copy loop up to `ebx` units, stop on `0x000a` | copy one line and advance `*edi` |
| `0x0049d351..0x0049d366` | if stopped early on `0x000a`, `*edi += 2`; `ret 4` | consume line terminator |

## Verification

```sh
cd tools/emu
.venv/bin/python ui_wide_line_read.py --exe /path/to/game.exe --mutation-check
```
