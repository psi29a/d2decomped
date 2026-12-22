# STORM: Negative power-of-10 table builder (`FUN_004142a0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004142a0` (99 bytes; cited in
`source-storm-init.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004142a0` | `storm_build_pow10_table` | 99 bytes (`0x004142a0..0x00414302`), zero arguments, plain `RET`, leaf x87 routine. Populates `200` IEEE-754 `double` entries (`1600` bytes) at `0x7788e0`: for outer exponent `k = 1..20` (`edx = -1..-20`) and inner digit `d = 0..9`, computes `10^k` by binary squaring of `[0x6cd040]` (`10.0`), takes `1.0 / 10^k`, multiplies by `d`, and stores the result at `0x7788e0 + ((k - 1) * 10 + d) * 8`. Verified by `tools/emu/storm_build_pow10_table.py --mutation-check` | not ported |

## `FUN_004142a0` (`storm_build_pow10_table`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004142a0..0x004142b4` | load `10.0` (`[0x6cd040]`) and `1.0` onto x87 stack; init `ecx = 0x7788e0`, `edx = -1` | initialize table pointer and exponent |
| `0x004142b5..0x004142f1` | inner loop `esi = 0..9`: binary exponentiation for `10^\|edx\|`, `1.0 / 10^k`, `FIMUL esi`, `FSTP qword [ecx-8]` | fill 10 digit entries for exponent `-k` |
| `0x004142f2..0x00414302` | decrement `edx` down to `-20`; pop x87 constants; `RET` | finish 20 decades and return |

## Verification

```sh
cd tools/emu
.venv/bin/python storm_build_pow10_table.py --exe /path/to/game.exe --mutation-check
```
