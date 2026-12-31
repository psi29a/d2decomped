# Character Select: Add classic notice line (`FUN_0043a5d0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0043a5d0` (62 bytes; cited in
`docs/research/re/char-select.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043a5d0` | `char_select_classic_notice_add` | 62 bytes (`0x0043a5d0..0x0043a60d`), no arguments, plain `RET`, two callees (`FUN_00524a30` string lookup, `char_select_line_add` at `0x0043a460`). Looks up string `0x1419` and string `0x141b` (if `DAT_007795ec == 1`) or `0x141a` (otherwise), copies `DAT_00779dc4` into `DAT_0070cc04`, and calls `char_select_line_add(s1, s2, 1, 0xc)`. Verified by `tools/emu/char_select_classic_notice_add.py --mutation-check` | no need: only a classic install shows it (char-select.md) |

## `FUN_0043a5d0` (`char_select_classic_notice_add`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0043a5d0..0x0043a5da` | `ecx = 0x1419; call 0x524a30` | fetch notice title string |
| `0x0043a5db..0x0043a5f4` | `ecx = ([0x7795ec] == 1) ? 0x141b : 0x141a; call 0x524a30` | fetch mode-dependent notice body string |
| `0x0043a5f5..0x0043a60d` | `[0x70cc04] = [0x779dc4]; char_select_line_add(s1, s2, 1, 0xc)` | record list count and append notice entry |

## Verification

```sh
cd tools/emu
.venv/bin/python char_select_classic_notice_add.py --exe /path/to/game.exe --mutation-check
```
