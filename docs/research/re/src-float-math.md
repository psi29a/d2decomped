# SOURCE: the log and pow float wrappers — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-08, read from
the local disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over each function's own range and `DumpBytes 0x516570 0x5165e6 0x10` for their
bytes (`grep -nE '^005165' build/gaps/functions.tsv` lists the rows of that span).
The wrappers take their operands as 32-bit floats on the stack, call one of the
two CRT math functions `crt_log` (names.tsv 00687ac0, one operand) and `crt_pow`
(names.tsv 00687c10, two operands), and hand the answer back in ST0. In each of
them the `FSTP` writes that answer over the first argument word and the closing
`FLD` pushes it once more, so the argument word comes back holding the answer.
The **d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00516570` | `float_log_ret4` | One stack word, cleaned by the callee (`ret 4`). `FLD float ptr [EBP + 0x8]` pushes the float the caller passed, `CALL 0x00687ac0` (`crt_log`) takes it from ST0 with no stack word of its own, `FSTP float ptr [EBP + 0x8]` writes the answer ST0 holds back over that same slot and pops the register stack, and `FLD float ptr [EBP + 0x8]` pushes it once more. The answer therefore leaves in ST0 and not in `EAX`, which keeps the value it went in with; the argument word is the only memory the function writes and ends up holding the answer, `PUSH EBP` / `POP EBP` keep `EBP`, no other register is written, and the `ret 4` leaves `ESP` 8 bytes above the entry `ESP`. `XrefsTo 0x516570` on 2026-12-08 lists no reference. | not compared |
| `FUN_00516590` | `float_pow_ret8` | Two stack words, cleaned by the callee (`ret 8`). `FLD float ptr [EBP + 0x8]` and `FLD float ptr [EBP + 0xc]` push the two floats the caller passed, so ST0 is the second one and ST1 the first; `CALL 0x00687c10` (`crt_pow`) takes both from the register stack with no stack word of its own, `FSTP float ptr [EBP + 0x8]` writes the answer ST0 holds over the first slot only and pops the register stack, and `FLD float ptr [EBP + 0x8]` pushes it once more. The answer leaves in ST0 and not in `EAX`, which keeps the value it went in with; the second argument word keeps the value the caller pushed, the first ends up holding the answer, `PUSH EBP` / `POP EBP` keep `EBP`, no other register is written, and the `ret 8` leaves `ESP` 12 bytes above the entry `ESP`. `XrefsTo 0x516590` on 2026-12-08 lists no reference. | not compared |

| `FUN_005165b0` | `float_log_caller_cleans` | One stack word, left for the caller (a plain `RET`). Its body is `FUN_00516570`'s up to the last two bytes: `FLD float ptr [EBP + 0x8]` pushes the float the caller passed, `CALL 0x00687ac0` (`crt_log`) takes it from ST0 with no stack word of its own, `FSTP float ptr [EBP + 0x8]` writes the answer ST0 holds back over that slot and pops the register stack, and `FLD float ptr [EBP + 0x8]` pushes it once more. The answer leaves in ST0 and not in `EAX`, which keeps the value it went in with; the argument word still ends up holding the answer but the plain `RET` leaves it on the stack for the caller to clean, so `ESP` comes back 4 bytes above the entry `ESP`, `PUSH EBP` / `POP EBP` keep `EBP` and no other register is written. `XrefsTo 0x5165b0` on 2026-12-08 lists no reference. | not compared |
| `FUN_005165d0` | `float_pow_caller_cleans` | Two stack words, left for the caller (a plain `RET`). Its body is `FUN_00516590`'s up to the last two bytes: the two `FLD`s push the floats at `[EBP + 0x8]` and `[EBP + 0xc]`, `CALL 0x00687c10` (`crt_pow`) takes both from the register stack, `FSTP float ptr [EBP + 0x8]` writes the answer ST0 holds over the first slot only and pops the register stack, and `FLD float ptr [EBP + 0x8]` pushes it once more. The answer leaves in ST0 and not in `EAX`; the first argument word ends up holding the answer and the second keeps the value the caller pushed, both words stay on the stack for the caller to clean, so `ESP` comes back 4 bytes above the entry `ESP`, `PUSH EBP` / `POP EBP` keep `EBP` and no other register is written. `XrefsTo 0x5165d0` on 2026-12-08 lists no reference. | not compared |
## `FUN_00516570` (`float_log_ret4`)

21 bytes, `558becd94508e845151700d95d08d945085dc20400` (`DumpBytes 0x516570
0x5165e6 0x10`):

```
00516570  PUSH EBP                       ; 55
00516571  MOV EBP,ESP                    ; 8b ec
00516573  FLD float ptr [EBP + 0x8]      ; d9 45 08
00516576  CALL 0x00687ac0                ; e8 45 15 17 00
0051657b  FSTP float ptr [EBP + 0x8]     ; d9 5d 08
0051657e  FLD float ptr [EBP + 0x8]      ; d9 45 08
00516581  POP EBP                        ; 5d
00516582  RET 0x4                        ; c2 04 00
```

`EBP` is `ESP` after the first push, so `[EBP + 8]` is the first stack word, the
one above the return address, and `FLD` puts it on the register stack where
`crt_log` looks for its operand. The `FSTP` over that slot is the compiler
reusing the parameter as a local: the word the caller pushed comes back holding
the value the callee answered with, which is also what the closing `FLD` reads.

The oracle is `tools/emu/float_log_pow.py`, the shared oracle of this family. It
runs game.exe's own code and hooks the two CRT math functions, because their
bodies are outside this family:

```
cd tools/emu
.venv/bin/python float_log_pow.py --exe "$D2_GAME_EXE" --count 300
.venv/bin/python float_log_pow.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

Both `crt_log` and `crt_pow` are hooked so the run shows which of them a function
called, and each answers a fresh random value per case carried in the case, the
two values differing. A hook reads the call site (the return word at `[ESP]`) and
the operand words (`[ESP + 12]`, and `[ESP + 16]` for the two-operand callee)
from the emulated stack, saves the return word in a cell and points the stub at a
heap snippet; that snippet pushes the saved word back where the `CALL` left it,
pops as many register-stack entries as this callee takes operands into cells,
pushes the case's answer and jumps to the address this function's `CALL` returns
to. It writes no register, so the registers the case reads after the return are
the ones the wrapper had.

The observables of a case are the hook event (the callee, the return address,
`ESP` at the call, the operand words it read and the seven registers it saw), the
argument words after the call, the 0x40 bytes below and at the entry `ESP` (the
word the `CALL` pushed and the saved `EBP` included), the seven registers, `ESP`,
`EIP == emu.RET_MAGIC`, the cells the snippet popped the operands into, the
answer cells and the snippet blocks, a heap buffer, and the x87 state after the
call: `FNSTSW AX` gives the status word, whose TOP field is 7 for the one entry
the call leaves, and `FSTP dword [EBP]` with `EBP` a cell puts ST0 in it and pops
that entry, so the next case starts on the stack it was entered with. The fixed
cases take their operand words, operands and answers from the boundary patterns —
+-0, the smallest subnormal, the smallest normal, 1.0 and -1.0, 2.0, the largest
finite, the infinities, a quiet NaN, a signalling NaN and the word edges — with
the second operand, the two answers and the registers taken at fixed offsets so
that no case has an operand equal to its answer, and the random cases draw any
dword and take a boundary pattern now and then; the run names the count of fixed
cases. The round trip through the 80-bit register keeps the payload of those
patterns, which is why the answer bits come back unchanged.
`--mutation-check` prints one `caught` line per defect it plants in the model:
the event (`call_site_off_by_one`, `event_esp_delta_zero`, `event_eax_is_answer`,
`event_ebp_is_incoming`, `event_argument_is_zero`, `event_callee_is_other`), the
store (`slot_keeps_argument`, `slot_is_zero`, `slot_is_second_argument`,
`store_at_next_word`, `second_word_cleared`, `above_caller_written`), the x87
answer (`st0_is_argument`, `st0_is_zero`, `status_empty`, `fstp_not_popping`,
`answer_is_other_callee`), the pops (`pops_keep_sentinel`, `pops_are_answers`),
the registers (`eax_is_answer`, `ecx_is_zero`, `ebx_is_zero`, `edx_is_zero`,
`esi_not_kept`, `edi_not_kept`, `ebp_not_kept`), the frame (`saved_ebp_missing`,
`below_written`, `heap_written`, `cell_written`, `snip_written`) and the `ESP`
(`esp_off_by_four`, `esp_off_by_eight`); the run names the count.
## `FUN_00516590` (`float_pow_ret8`)

24 bytes, `558becd94508d9450ce872161700d95d08d945085dc20800` (`DumpBytes
0x516570 0x5165e6 0x10`):

```
00516590  PUSH EBP                       ; 55
00516591  MOV EBP,ESP                    ; 8b ec
00516593  FLD float ptr [EBP + 0x8]      ; d9 45 08
00516596  FLD float ptr [EBP + 0xc]      ; d9 45 0c
00516599  CALL 0x00687c10                ; e8 72 16 17 00
0051659e  FSTP float ptr [EBP + 0x8]     ; d9 5d 08
005165a1  FLD float ptr [EBP + 0x8]      ; d9 45 08
005165a4  POP EBP                        ; 5d
005165a5  RET 0x8                        ; c2 08 00
```

The two `FLD`s push the arguments in order, so the second word the caller pushed
is ST0 and the first is ST1, the order `crt_pow` reads them in; the `FSTP` then
writes the answer over the first word, which is the parameter slot the compiler
reused as a local, and leaves the second word as the caller left it.

The oracle is the same `tools/emu/float_log_pow.py` as the section above, which
hooks `crt_pow` for this function and its second argument word as an observable
of its own:

```
cd tools/emu
.venv/bin/python float_log_pow.py --exe "$D2_GAME_EXE" --count 300
.venv/bin/python float_log_pow.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The hook event for this function names `crt_pow` at the return address
`0x51659e` and reads both operand words (`[ESP + 12]` the first, `[ESP + 16]` the
second), the snippet pops both into their cells and pushes the answer, and the
`ret 8` leaves `ESP` 12 bytes above the entry `ESP`. The fixed cases, the
observables and the mutants are the ones the section above describes, the mutant
`second_word_cleared` asking for the second argument word to be zeroed here; the
run names the counts.

## `FUN_005165b0` (`float_log_caller_cleans`)

19 bytes, `558becd94508e805151700d95d08d945085dc3` (`DumpBytes 0x516570
0x5165e6 0x10`):

```
005165b0  PUSH EBP                       ; 55
005165b1  MOV EBP,ESP                    ; 8b ec
005165b3  FLD float ptr [EBP + 0x8]      ; d9 45 08
005165b6  CALL 0x00687ac0                ; e8 05 15 17 00
005165bb  FSTP float ptr [EBP + 0x8]     ; d9 5d 08
005165be  FLD float ptr [EBP + 0x8]      ; d9 45 08
005165c1  POP EBP                        ; 5d
005165c2  RET                            ; c3
```

Its instructions are `FUN_00516570`'s, equivalent after relocation apart from
the cleanup: the `CALL` at 0x5165b6 is `e8 05 15 17 00` to 0x687ac0 where the
one at 0x516576 is `e8 45 15 17 00` to the same address, and the two end on
`c3` instead of `c2 04 00`, so the operand word stays on the stack, still
holding the answer the call wrote over it.

The oracle is the same `tools/emu/float_log_pow.py` as the section above:

```
cd tools/emu
.venv/bin/python float_log_pow.py --exe "$D2_GAME_EXE" --count 300
.venv/bin/python float_log_pow.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The hook event is `crt_log` at the return address `0x5165bb` with the one operand
word at `[ESP + 12]`, and the observable that differs from `FUN_00516570` is
`ESP`: the plain `RET` leaves the entry `ESP` + 4, and the mutants `esp_off_by_four`
and `esp_off_by_eight` ask for the values a `ret 4` and a `ret 8` would leave. The
fixed cases, the observables and the mutants are the ones the section above
describes; the run names the counts.

## `FUN_005165d0` (`float_pow_caller_cleans`)

22 bytes, `558becd94508d9450ce832161700d95d08d945085dc3` (`DumpBytes 0x516570
0x5165e6 0x10`):

```
005165d0  PUSH EBP                       ; 55
005165d1  MOV EBP,ESP                    ; 8b ec
005165d3  FLD float ptr [EBP + 0x8]      ; d9 45 08
005165d6  FLD float ptr [EBP + 0xc]      ; d9 45 0c
005165d9  CALL 0x00687c10                ; e8 32 16 17 00
005165de  FSTP float ptr [EBP + 0x8]     ; d9 5d 08
005165e1  FLD float ptr [EBP + 0x8]      ; d9 45 08
005165e4  POP EBP                        ; 5d
005165e5  RET                            ; c3
```

Its instructions are `FUN_00516590`'s, equivalent after relocation apart from
the cleanup: the `CALL` at 0x5165d9 is `e8 32 16 17 00` to 0x687c10 where the
one at 0x516599 is `e8 72 16 17 00` to the same address, and the two end on
`c3` instead of `c2 08 00`, so neither operand word is popped, and the answer
the `FSTP` wrote over the first of them stays there for the caller.

The oracle is the same `tools/emu/float_log_pow.py` as the section above:

```
cd tools/emu
.venv/bin/python float_log_pow.py --exe "$D2_GAME_EXE" --count 300
.venv/bin/python float_log_pow.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The hook event is `crt_pow` at the return address `0x5165de` with the two operand
words at `[ESP + 12]` and `[ESP + 16]`, the snippet pops both and pushes the
answer, and the observable that differs from `FUN_00516590` is `ESP`: the plain
`RET` leaves the entry `ESP` + 4. The fixed cases, the observables and the mutants
are the ones the section above describes; the run names the counts.
