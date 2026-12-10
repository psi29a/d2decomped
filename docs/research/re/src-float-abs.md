# SOURCE: an absolute value on the x87 stack — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-08, read from
the local disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over each function's own range and `DumpBytes` for its instruction bytes. Both
take one 32-bit float on the stack, clear its sign bit with `FABS` and give the
answer back in ST0; they differ in who cleans that word. The body
`d9 45 08 d9 e1 d9 5d 08 d9 45 08` occurs at these two addresses and no other in
the mapped image (a scan of the mapped image through `tools/emu/emu.py`,
2026-12-08). The **d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004722f0` | `float_abs_ret4` | One stack word, cleaned by the callee (`ret 4`): the float the caller pushed is read at `[EBP + 0x8]` by `FLD`, `FABS` clears its sign bit, `FSTP` writes it back over the same slot and pops the register stack, and a second `FLD` pushes it once more. So the answer comes back in ST0 — not in `EAX`, which keeps the value it went in with — and the argument word holds the absolute value afterwards. `PUSH EBP` / `POP EBP` keep `EBP`, no other register is written, the argument word is the only memory written outside the frame (`PUSH EBP` writes the saved frame pointer at the entry `ESP - 4`), and the `ret 4` leaves `ESP` 8 bytes above the entry `ESP`. No read past the argument word and no clamp: the function's own instructions change only the sign bit, so -0 comes back as +0 and a quiet NaN keeps its payload; a native x87 raises the invalid flag and quiets the signalling NaN 0x7fa00000 to 0x7fe00000 on the load, setting no other flag, while the denormal flag comes from the smallest-subnormal input 0x00000001, which the native run stores unchanged; Unicorn 2.1.4 models neither, storing the signalling payload unchanged and leaving the status word at 0x3800, so the oracle's smallest-subnormal and signalling-NaN pairs are emulator regressions. `XrefsTo 0x4722f0` on 2026-12-08 lists no reference. | not compared |
| `FUN_00472310` | `float_abs_caller_cleans` | The same body as `FUN_004722f0` down to its last two bytes (`55 8b ec d9 45 08 d9 e1 d9 5d 08 d9 45 08 5d`), the argument word and the ST0 answer included; the difference is the `RET` with no operand. It is over the return word only, so the float word stays for the caller to clean and `ESP` comes back 4 bytes above the entry `ESP`, and the argument word still ends up holding the absolute value the call answered with. `XrefsTo 0x472310` on 2026-12-08 lists no reference. | not compared |

## `FUN_004722f0` (`float_abs_ret4`)

18 bytes, `558becd94508d9e1d95d08d945085dc20400` (`DumpBytes 0x4722f0 0x472302
0x12`):

```
004722f0  PUSH EBP                       ; 55
004722f1  MOV EBP,ESP                    ; 8b ec
004722f3  FLD float ptr [EBP + 0x8]      ; d9 45 08
004722f6  FABS                           ; d9 e1
004722f8  FSTP float ptr [EBP + 0x8]     ; d9 5d 08
004722fb  FLD float ptr [EBP + 0x8]      ; d9 45 08
004722fe  POP EBP                        ; 5d
004722ff  RET 0x4                        ; c2 04 00
```

The `FSTP` over the argument slot is the compiler reusing the parameter as a
local: the word the caller pushed comes back holding the value the callee
answered with. `EBP` is `ESP` after the first push, so `[EBP + 8]` is the first
stack word, the one above the return address.

The oracle is `tools/emu/float_abs_ret4.py`; it runs game.exe's own code and
hooks nothing, the function calling no other game.exe function:

```
cd tools/emu
.venv/bin/python float_abs_ret4.py --exe "$D2_GAME_EXE" --count 300
.venv/bin/python float_abs_ret4.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

It checks the executable hash, requires `EIP` at the return sentinel and the
`ESP` the `ret 4` leaves, and compares the argument word, the x87 answer and the
registers with the model of the reading. Watched memory is the 0x40 bytes below
the entry `ESP` (the last dword the saved `EBP`), the 0x40 bytes at and above it
(the return word, the argument word and the caller's word above it), a heap
buffer, the cell the probe writes and the two snippets the probe runs from, the
seven registers, `EIP` and `ESP`. The x87 state is read after the call with two
snippets run from the heap: `FNSTSW AX; RET` gives the status word, whose TOP
field is 7 for the one entry the call leaves, and `FSTP dword [EBP]; RET` with
`EBP` the cell puts ST0 in it and pops that entry, so the next case starts on the
stack the call was entered with. The fixed cases take the sign bit on both sides
of the `FABS` for eight magnitudes: +-0, the smallest subnormal, the smallest
normal, 1.0, the largest finite, the infinities, a quiet NaN and a signalling
NaN; the random cases draw any dword and flip its sign half of the time.
`--mutation-check` prints one `caught` line per defect it plants in the model —
the argument word (`slot_keeps_argument`, `slot_is_zero`, `slot_is_negated`,
`slot_is_inverted`, `store_at_return_word`, `store_at_caller_word`,
`above_caller_written`), the x87 answer (`st0_is_argument`, `st0_is_zero`,
`no_final_fld`, `fstp_not_popping`), the registers (`eax_is_result_bits`,
`ecx_is_zero`, `ebx_is_zero`, `edx_is_zero`, `esi_not_kept`, `edi_not_kept`,
`ebp_not_kept`), the frame (`saved_ebp_missing`, `below_written`, `heap_written`)
and the `ESP` (`esp_off_by_four`); the run names the count.
## `FUN_00472310` (`float_abs_caller_cleans`)

16 bytes, `558becd94508d9e1d95d08d945085dc3` (`DumpBytes 0x472310 0x472320
0x10`):

```
00472310  PUSH EBP                       ; 55
00472311  MOV EBP,ESP                    ; 8b ec
00472313  FLD float ptr [EBP + 0x8]      ; d9 45 08
00472316  FABS                           ; d9 e1
00472318  FSTP float ptr [EBP + 0x8]     ; d9 5d 08
0047231b  FLD float ptr [EBP + 0x8]      ; d9 45 08
0047231e  POP EBP                        ; 5d
0047231f  RET                            ; c3
```

Its first 14 bytes are the first 14 bytes of `FUN_004722f0`'s body, and the two
end on `c3` instead of `c2 04 00`, which is the whole difference: this one leaves
the argument word on the stack for its caller.

The oracle is `tools/emu/float_abs_caller_cleans.py`; it runs game.exe's own code
and hooks nothing, the function calling no other game.exe function:

```
cd tools/emu
.venv/bin/python float_abs_caller_cleans.py --exe "$D2_GAME_EXE" --count 300
.venv/bin/python float_abs_caller_cleans.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

It checks the executable hash, requires `EIP` at the return sentinel and the
`ESP` the plain `RET` leaves, which is the entry `ESP` + 4 because the argument
word stays, and compares the argument word, the x87 answer and the registers with
the model of the reading. The watched memory, the `FNSTSW` / `FSTP` probes and
the fixed cases are the ones the section above describes; the mutants are the
same list with `esp_off_by_four` asking for the `ESP` a `ret 4` would leave, and
the run names the count.
