# SOURCE: the square root float wrapper — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-09, read from
the local disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over the function's own range and `DumpBytes 0x4e4080 0x4e40a0 0x10` for its
bytes. The wrapper takes its operand as a 32-bit float on the stack, calls the
CRT math entry `__CIsqrt` (names.tsv 006879c0, one operand, whose x87 body
`FUN_006879dd` is described in [crt.md](crt.md)), and hands the answer back in
ST0. The `FSTP` writes that answer over the argument word and the closing `FLD`
pushes it once more, so the argument word comes back holding the answer. The
**d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004e4060` | `float_sqrt_ret4` | One stack word, cleaned by the callee (`ret 4`). Its body is `FUN_004e4080`'s up to the last three bytes: `FLD float ptr [EBP + 0x8]` pushes the float the caller passed, `CALL 0x006879c0` (`__CIsqrt`) takes it from ST0 with no stack word of its own, `FSTP float ptr [EBP + 0x8]` writes the answer ST0 holds back over that slot and pops the register stack, and `FLD float ptr [EBP + 0x8]` pushes it once more. The answer leaves in ST0 and not in `EAX`, which keeps the value it went in with unless the operand is negative and not -0, where `__CIsqrt` takes its domain-error path and leaves the error type 1 in `EAX` (crt.md:217); the argument word ends up holding the answer and the `ret 4` takes it off the stack, so `ESP` comes back 8 bytes above the entry `ESP`. `PUSH EBP` / `POP EBP` keep `EBP` and no other register is written. `XrefsTo 0x4e4060` on 2026-12-09 lists no reference. | not compared |
| `FUN_004e4080` | `float_sqrt_caller_cleans` | One stack word, left for the caller (a plain `RET`). `FLD float ptr [EBP + 0x8]` pushes the float the caller passed, `CALL 0x006879c0` (`__CIsqrt`) takes it from ST0 with no stack word of its own, `FSTP float ptr [EBP + 0x8]` writes the answer ST0 holds back over that slot and pops the register stack, and `FLD float ptr [EBP + 0x8]` pushes it once more. The answer leaves in ST0 and not in `EAX`, which keeps the value it went in with unless the operand is negative and not -0, where `__CIsqrt` takes its domain-error path and leaves the error type 1 in `EAX` (crt.md:217); the argument word still ends up holding the answer but the plain `RET` leaves it on the stack for the caller to clean, so `ESP` comes back 4 bytes above the entry `ESP`. `PUSH EBP` / `POP EBP` keep `EBP`, no other register is written. `XrefsTo 0x4e4080` on 2026-12-09 lists no reference. | not compared |
## `FUN_004e4060` (`float_sqrt_ret4`)

21 bytes, `558becd94508e855391a00d95d08d945085dc20400` (`DumpBytes 0x4e4060
0x4e4080 16`), then eleven `cc` bytes up to the next function at `0x4e4080`:

```
004e4060  PUSH EBP                       ; 55
004e4061  MOV EBP,ESP                    ; 8b ec
004e4063  FLD float ptr [EBP + 0x8]      ; d9 45 08
004e4066  CALL 0x006879c0                ; e8 55 39 1a 00   (__CIsqrt)
004e406b  FSTP float ptr [EBP + 0x8]     ; d9 5d 08
004e406e  FLD float ptr [EBP + 0x8]      ; d9 45 08
004e4071  POP EBP                        ; 5d
004e4072  RET 0x4                        ; c2 04 00
```

The two wrappers differ only in the last three bytes, and the `CALL`
displacement moves with them: `0x1a3955` here against `0x1a3935` in
`FUN_004e4080`, both landing on `0x6879c0`.

The oracle is `tools/emu/float_sqrt_ret4.py`; it hooks `0x006879c0` the same
way `float_sqrt_caller_cleans.py` does:

```
cd tools/emu
.venv/bin/python float_sqrt_ret4.py --exe "$D2_GAME_EXE" --count 300
.venv/bin/python float_sqrt_ret4.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

It checks the executable hash, requires `EIP` at the return sentinel and the
`ESP` the `ret 4` leaves, and compares the argument word, the x87 answer and the
registers with the model of the reading. `--mutation-check` prints one `caught`
line per defect it plants, the same list `float_sqrt_caller_cleans.py` plants;
the run names the count.



## `FUN_004e4080` (`float_sqrt_caller_cleans`)

19 bytes, `558becd94508e835391a00d95d08d945085dc3` (`DumpBytes 0x4e4080
0x4e40a0 0x10`), then thirteen `cc` up to the next function at `0x4e40a0`:

```
004e4080  PUSH EBP                       ; 55
004e4081  MOV EBP,ESP                    ; 8b ec
004e4083  FLD float ptr [EBP + 0x8]      ; d9 45 08
004e4086  CALL 0x006879c0                ; e8 35 39 1a 00   (__CIsqrt)
004e408b  FSTP float ptr [EBP + 0x8]     ; d9 5d 08
004e408e  FLD float ptr [EBP + 0x8]      ; d9 45 08
004e4091  POP EBP                        ; 5d
004e4092  RET                            ; c3
```

`EBP` is `ESP` after the first push, so `[EBP + 0x8]` is the first stack word,
the one above the return address. The `CALL` pushes its return word, and the
`FSTP` writes the answer over the argument word while popping the register
stack; the closing `FLD` puts that answer back on it, which is why the status
word after the call has its TOP field at 7.

`__CIsqrt` is the CRT entry `docs/research/re/game-functions.tsv` lists at
`006879c0`; its x87 body is `fsqrt`, and [crt.md](crt.md) records that a
negative argument other than -0 is a domain error. The wrapper adds nothing to
that: it does not test the sign and it clamps nothing.

The oracle is `tools/emu/float_sqrt_caller_cleans.py`; it runs game.exe's own
code and hooks `0x006879c0`, so the answer is an input of each case and the
wrapper's own effects stay observable:

```
cd tools/emu
.venv/bin/python float_sqrt_caller_cleans.py --exe "$D2_GAME_EXE" --count 300
.venv/bin/python float_sqrt_caller_cleans.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The hook records the callee, the return word it is entered on, `ESP` minus the
entry `ESP`, the argument word above the frame and the seven registers, then
jumps into a heap snippet that stores the operand into a cell, pushes the cell's
answer and jumps on to the return site `0x004e408b`. The oracle checks the
executable hash, requires `EIP` at the return sentinel and the `ESP` the plain
`RET` leaves, and compares the argument word, the x87 answer and the registers
with the model of the reading. Watched memory is the 0x40 bytes below the entry
`ESP` (the saved `EBP`, the return word the hook replaces and the caller's
words), the 0x40 bytes at and above it (the return word, the argument word and
the caller's word above it), a heap buffer, the cell the snippet writes and the
snippet itself, the seven registers, `EIP` and `ESP`. The x87 state is read
after the call with two snippets run from the heap: `FNSTSW AX; RET` gives the
status word, whose TOP field is 7 for the one entry the call leaves, and
`FSTP dword [EBP]; RET` with `EBP` the cell puts ST0 in it and pops that entry,
so the next case starts on the register stack the call was entered with. The
fixed cases take fifteen boundary words: +-0, the smallest subnormal, the
smallest normal, 1.0, -1.0, 2.0, the largest finite, the infinities, a quiet
NaN, a signalling NaN and the word edges; the random cases draw any dword and
take a boundary word a quarter of the time. `--mutation-check` prints one
`caught` line per defect it plants in the model — the recorded event
(`call_site_off_by_one`, `event_esp_delta_zero`, `event_argument_is_zero`,
`event_eax_is_answer`, `event_ebp_is_zero`, `event_callee_is_other`), the
argument word (`slot_keeps_argument`, `slot_is_zero`, `store_at_return_word`,
`above_caller_written`), the x87 answer (`st0_is_argument`, `st0_is_zero`,
`status_empty`, `fstp_not_popping`), the registers (`eax_is_answer`,
`ecx_is_zero`, `edx_is_zero`, `ebx_is_zero`, `esi_not_kept`, `edi_not_kept`,
`ebp_not_kept`), the frame (`saved_ebp_missing`, `below_written`, `heap_written`,
`cell_written`, `snip_written`) and the `ESP` (`esp_off_by_four`,
`esp_off_by_eight`); the run names the count.
