# Unicode: `bsearch` glyph lookup (`FUN_00527b00`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00527b00` (73 bytes; cited in
`docs/research/re/tbl-strings.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00527b00` | `unicode_bsearch_glyph` | 73 bytes (`0x00527b00..0x00527b48`), custom register `uint32(AX=code)`, `RET`. Control codes `< 0x20` return zero-extended `AX` directly. Otherwise runs CRT `bsearch` (`0x006881b1`) with comparator `FUN_00527ae0` over the `word [0x00882b20]` 4-byte entries at `dword [0x00882b24]` keyed on offset `+2`; returns `0xFFFFFFFF` on miss or zero-extended `word [hit]` on hit. Verified by `tools/emu/unicode_bsearch_glyph.py --mutation-check` | not ported |

## `FUN_00527b00` (`unicode_bsearch_glyph`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00527b00..0x00527b10` | `cmp ax, 0x20; jae; movzx eax, ax; ret` | fast-path identity for codes `< 0x20` |
| `0x00527b11..0x00527b34` | `bsearch(&key, [0x882b24], u16([0x882b20]), 4, 0x527ae0)` | binary search 4-byte glyph table by key at `+2` |
| `0x00527b37..0x00527b48` | `test eax, eax; jne; or eax, -1` / `movzx eax, word [eax]` | return `-1` on miss or mapped 16-bit glyph |

## Verification

```sh
cd tools/emu
.venv/bin/python unicode_bsearch_glyph.py --exe /path/to/game.exe --mutation-check
```
