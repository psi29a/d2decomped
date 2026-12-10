# SOURCE: the float pow10 clamp — game.exe 1.14d

One row of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256 `631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`):
`Disasm` over the function's own range and `DumpBytes 0x516670 0x5166d0 0x10` for
its bytes (`grep -nE '^005166' build/gaps/functions.tsv` lists the row). The
function scales one 32-bit float stack argument by 1/2000, raises 10.0 to that
power through `crt_pow` (names.tsv 00687c10, two operands) and clamps the answer
between 0.0 and 1.0 with two comparisons against five double constants of the
image. The **d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00516670` | `float_pow10_clamp` | One stack float, cleaned by the callee (`ret 4`). With the argument `x`: `x + 1e-4 > 0.0` answers 1.0; otherwise `x - 1e-4 < -10000.0` answers 0.0; otherwise `FDIV` puts `x / 2000.0` in ST0, `FLD` pushes 10.0, `FXCH` swaps the two and `CALL 0x00687c10` (`crt_pow`) answers `10.0 ** (x / 2000.0)`. The answer leaves in ST0; `FSTP float ptr [EBP + 0x8]` writes it over the argument word, which ends up holding the answer, and the closing `FLD` pushes it once more. The two `FCOMP`s leave condition bits in the status word and each `FNSTSW AX` leaves the status word in the low half of `EAX`; `PUSH EBP` / `POP EBP` keep `EBP`. `XrefsTo 0x516670` on 2026-12-09 lists one reference, the call of `FUN_00513c50` at `0x513c81`. | not compared |

## `FUN_00516670` (`float_pow10_clamp`)

93 bytes, `558becd94508d9c0dd0528eb6d00dcc1d9c9dc1d20ef6c00dfe0f6c441750add9ddd8d9e85dc20400d8e9dc1d38eb6d00dfe0f6c4057a08ddd8d9ee5dc20400dc3530eb6d00dd0540d06c00d9c9e84d151700d95d08d945085dc20400` (`DumpBytes 0x516670 0x5166d0 0x10`; the three `cc` bytes past the `RET` are padding):

```
00516670  PUSH EBP                        ; 55
00516671  MOV EBP,ESP                     ; 8b ec
00516673  FLD float ptr [EBP + 0x8]       ; d9 45 08
00516676  FLD ST0                         ; d9 c0         x, x
00516678  FLD double ptr [0x006deb28]     ; dd 05 28 eb 6d 00    ADD = 1e-4
0051667e  FADD ST1,ST0                    ; dc c1         ST1 = x + ADD
00516680  FXCH                            ; d9 c9         ST0 = x + ADD
00516682  FCOMP double ptr [0x006cef20]   ; dc 1d 20 ef 6c 00    ZERO = 0.0, pop
00516688  FNSTSW AX                       ; df e0
0051668a  TEST AH,0x41                    ; f6 c4 41
0051668d  JNZ 0x00516699                  ; 75 0a
0051668f  FSTP ST1                        ; dd d9         drop x
00516691  FSTP ST0                        ; dd d8         drop ADD
00516693  FLD1                            ; d9 e8         1.0
00516695  POP EBP                         ; 5d
00516696  RET 0x4                         ; c2 04 00
00516699  FSUBR ST0,ST1                   ; d8 e9         ST0 = x - ADD
0051669b  FCOMP double ptr [0x006deb38]   ; dc 1d 38 eb 6d 00    LOW = -10000.0, pop
005166a1  FNSTSW AX                       ; df e0         ST0 is x again
005166a3  TEST AH,0x5                     ; f6 c4 05
005166a6  JP 0x005166b0                   ; 7a 08
005166a8  FSTP ST0                        ; dd d8         drop x
005166aa  FLDZ                            ; d9 ee         0.0
005166ac  POP EBP                         ; 5d
005166ad  RET 0x4                         ; c2 04 00
005166b0  FDIV double ptr [0x006deb30]    ; dc 35 30 eb 6d 00    DIV = 2000.0
005166b6  FLD double ptr [0x006cd040]     ; dd 05 40 d0 6c 00    TEN = 10.0
005166bc  FXCH                            ; d9 c9         ST0 = x / DIV
005166be  CALL 0x00687c10                 ; e8 4d 15 17 00
005166c3  FSTP float ptr [EBP + 0x8]      ; d9 5d 08      the answer over x
005166c6  FLD float ptr [EBP + 0x8]       ; d9 45 08
005166c9  POP EBP                         ; 5d
005166ca  RET 0x4                         ; c2 04 00
```

The five doubles, by the addresses their instructions name (the values are the
bytes at those addresses in the local game.exe, and the oracle re-reads them on
each run and stops on a mismatch):

| Address | Value | Used at |
|---|---|---|
| `0x006cd040` | 10.0 | the `FLD` of `0x5166b6` (`TEN`) |
| `0x006cef20` | 0.0 | the `FCOMP` of `0x516682` (`ZERO`) |
| `0x006deb28` | 9.999999747378752e-05 (the float `1e-4` widened) | the `FLD` of `0x516678` (`ADD`) |
| `0x006deb30` | 2000.0 | the `FDIV` of `0x5166b0` (`DIV`) |
| `0x006deb38` | -10000.0 | the `FCOMP` of `0x51669b` (`LOW`) |

The argument `x` enters through `[EBP + 0x8]`. The first two `FLD`s copy it and
the third pushes `ADD`, `FADD ST1,ST0` forms `x + ADD` and `FXCH` puts it in
ST0; the first `FCOMP` compares it against `ZERO` and pops, leaving `ADD` in ST0
and `x` in ST1. A NaN argument is unordered in that comparison, and the
`TEST AH, 0x41` / `JNZ` pair jumps on unless the comparison is greater: the
status bits the run confirms are 0x0000 for "greater", 0x0100 for "less",
0x4000 for "equal" and 0x4500 for "unordered", so only "greater" falls through
to the 1.0 arm, which drops both copies (`FSTP ST1`, `FSTP ST0`) and pushes
1.0 (`FLD1`). "Less", "equal" and "unordered" continue at `0x516699`.

There `FSUBR ST0,ST1` forms `x - ADD` in ST0 while ST1 keeps `x`, the second
`FCOMP` compares `x - ADD` against `LOW` and pops, and ST0 is `x` again. The
`TEST AH, 0x5` / `JP` pair takes the pow arm on an AND result of 0x00 ("greater",
"equal") or 0x05 ("unordered", both masked bits set, even parity) and falls
through to the 0.0 arm on 0x01 ("less", odd parity); the 0.0 arm drops `x`
(`FSTP ST0`) and pushes 0.0 (`FLDZ`). The pow arm divides the argument: `FDIV`
takes `x / DIV` into ST0, `FLD` pushes `TEN`, `FXCH` swaps them so ST0 is
`x / 2000.0` and ST1 is 10.0, and `crt_pow` answers `10.0 ** (x / 2000.0)`.
`FSTP float ptr [EBP + 0x8]` rounds the answer to 32 bits and writes it over
the argument word, the closing `FLD` pushes it once more, and the `RET 0x4`
leaves `ESP` 8 bytes above the entry `ESP`.

The arm the argument picks: `x + 1e-4 > 0.0` answers 1.0, otherwise
`x - 1e-4 < -10000.0` answers 0.0 and the rest answers `crt_pow`. A NaN
argument is unordered in both comparisons and takes the pow arm, `-inf` takes
the 0.0 arm and `-1e-4` takes the pow arm through the equal case of the first
comparison. The fixed cases walk the boundary patterns of the 32-bit float
domain (±0, the smallest subnormal, the smallest normal, 1.0 and -1.0, 2.0, the
largest finite, the infinities, a quiet NaN, a signalling NaN, the word edges)
plus the words that sit on the two edges (`ADD`, `-ADD`, `-10000.0`, `-9999.0`
and `-2000.0`), and the random cases draw any dword and take a boundary pattern
now and then.

The oracle is `tools/emu/float_pow10_clamp.py`:

```
cd tools/emu
.venv/bin/python float_pow10_clamp.py --exe "$D2_GAME_EXE" --count 300
.venv/bin/python float_pow10_clamp.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The hook event is `crt_pow` at the return address `0x5166c3` with the argument
word `x` at `[ESP + 12]`; the snippet pops the two register-stack entries
(`x / 2000.0` and `10.0`) into 8-byte cells and pushes the case's answer, and
the seven registers the case reads after the return are the seven the function
had, with the low half of `EAX` holding the status word of the second
comparison. The observables of a case: the hook event, the two status words the
`FNSTSW AX` instructions leave (a sentinel while an arm does not reach them),
the argument word after the call, the 0x40 bytes below and at the entry `ESP`,
the 0x80-byte scratch buffer, the answer cell, the snippet block, the two popped
cells, the x87 status word and ST0 after the call (read back with `FNSTSW AX`
and `FSTP dword [EBP]` probes), `ESP`, `EIP == emu.RET_MAGIC` and the seven
registers. The mutants cover the arms and their answers, the hook event fields,
the status words and their TOP fields, the memory writes and the seven
registers; the run prints one `caught` line per mutant, so that run is where
the count comes from.