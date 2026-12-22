# TEXT: Unsigned UTF-16 string comparator (`FUN_005264f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005264f0` (65 bytes; cited in
`frontend-mainmenus.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005264f0` | `utf16_strcmp` | 65 bytes (`0x005264f0..0x00526530`), fastcall (`ECX=s1`, `EDX=s2`), plain `RET`, leaf function. Compares two NUL-terminated arrays of unsigned 16-bit code units (`uint16_t`). Returns `-1` (`0xffffffff`) when `s1 < s2`, `1` when `s1 > s2`, and `0` when equal. Verified by `tools/emu/utf16_strcmp.py --mutation-check` | not ported |

## `FUN_005264f0` (`utf16_strcmp`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005264f0..0x0052651c` | walk `uint16_t` pairs while nonzero and equal, advancing `ECX` and `EDX` by `2` | find first differing or terminating code unit |
| `0x0052651d..0x00526530` | unsigned `CMP [EDX], [ECX]`; return `-1`, `0`, or `1` via `JBE`/`SBB`/`NEG` | return three-way unsigned order |

## Verification

```sh
cd tools/emu
.venv/bin/python utf16_strcmp.py --exe /path/to/game.exe --mutation-check
```
