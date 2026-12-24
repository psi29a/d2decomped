# Fixed-point range wide formatter (`FUN_004e7610`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`004e7610` (64 bytes; cited in `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004e7610` | `format_fixed_range_wide` | 64 bytes (`0x004e7610..0x004e764d`), custom register convention (`ESI`, `EDX`, `ECX`, `EAX` = 4 signed `%d` values) + stack `(out_buf, show_plus)`, `RET 8`. Formats `"+%d.%d-%d.%d"` when `show_plus != 0` or `"%d.%d-%d.%d"` otherwise into a 32-byte stack buffer via `USER32.dll!wsprintfA`, then converts via `utf8_to_units(out_buf, buf, 0x20)` (`FUN_00526320`). Verified by `tools/emu/format_fixed_range_wide.py --mutation-check` | not ported |

## `FUN_004e7610` (`format_fixed_range_wide`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004e7610..0x004e7639` | push `eax, ecx, edx, esi`, format string, `&buf`; `call [wsprintfA]` | format narrow fixed-point range string |
| `0x004e763a..0x004e764d` | `add esp, 0x18`; `utf8_to_units([ebp+8], &buf, 0x20)`; `ret 8` | convert into caller's wide buffer |

## Verification

```sh
cd tools/emu
.venv/bin/python format_fixed_range_wide.py --exe /path/to/game.exe --mutation-check
```
