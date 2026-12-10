# SOURCE: the Blended Shadows option write — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-08, read from the
local disassembly. `FUN_0047d040` takes the option value out of the object `ECX` names
and passes it on twice: to the registry write [ui-module-frontier.md](ui-module-frontier.md)
documents for the automap option setters, and to `FUN_004f5200`, the Video Options store
[stubs.md](stubs.md) lists at its Blended Shadows row. Neither callee has a names.tsv
row and both are cited by address. Re-check with `tools/ghidra/fn.py <address>`. The
**d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047d040` | `blended_shadows_value_set` | `PUSH ESI` keeps the caller's `ESI` at the entry ESP - 4 and `MOV ESI,ECX` takes the options object, whose dword at `+0x124` is the value. The frame pushes that value and then three immediate words, so the registry write `FUN_004150e0` is entered with four stack words — the key `0x6cc8b8` (`Diablo II`), the value name `0x6d73b8` (`Blended Shadows`), the type `0` and the value, at `[ebp+0x8]` .. `[ebp+0x14]` in that order — which the callee cleans (`ret 0x10` at `0x41515d`). `MOV ECX,dword ptr [ESI + 0x124]` reads the same dword again, pushes it and calls `FUN_004f5200`, the 21-byte store that writes `DAT_0072da5c` and cleans its one word (`ret 4`); nothing loads `EAX` between the two calls, so the store is entered with `EAX` still holding the answer of the registry write. `POP ESI` and the plain `RET` leave the entry ESP + 4, `ESI` comes back as it went in, `ECX` comes back as the second read left it — the value, not the object — and `EAX` comes back as the store left it. The two `CALL`s leave their return words `0x47d05b` and `0x47d067`, the second of them over the type `0` the first call pushed at the entry ESP - 0xc. The function has no branch and writes nothing of its own. `XrefsTo 0x47d040` on 2026-12-08 lists no reference, and `build/gaps/functions.tsv` on 2026-12-08 counts 0 callers and 2 callees. Run: `cd tools/emu && .venv/bin/python blended_shadows_value_set.py --exe /path/to/game.exe --mutation-check` | not compared |

## The reading

`FUN_0047d040` (0x47d040..0x47d068, 41 bytes, read 2026-12-08 with `Disasm`) is

    0047d040  PUSH ESI                        ; 56
    0047d041  MOV ESI,ECX                     ; 8b f1
    0047d043  MOV EAX,dword ptr [ESI + 0x124] ; 8b 86 24 01 00 00
    0047d049  PUSH EAX                        ; 50
    0047d04a  PUSH 0x0                        ; 6a 00
    0047d04c  PUSH 0x6d73b8                   ; 68 b8 73 6d 00
    0047d051  PUSH 0x6cc8b8                   ; 68 b8 c8 6c 00
    0047d056  CALL 0x004150e0                 ; e8 85 80 f9 ff
    0047d05b  MOV ECX,dword ptr [ESI + 0x124] ; 8b 8e 24 01 00 00
    0047d061  PUSH ECX                        ; 51
    0047d062  CALL 0x004f5200                 ; e8 99 81 07 00
    0047d067  POP ESI                         ; 5e
    0047d068  RET                             ; c3

`DumpBytes 0x47d040 0x47d069` (2026-12-08) gives the 41 bytes

    56 8b f1 8b 86 24 01 00 00 50 6a 00 68 b8 73 6d 00 68 b8 c8 6c 00
    e8 85 80 f9 ff 8b 8e 24 01 00 00 51 e8 99 81 07 00 5e c3

The frame from the entry `ESP` down is: the return word `0x47d05b` the first `CALL`
leaves at the entry ESP - 0x18, the key at the entry ESP - 0x14, the value name at the
entry ESP - 0x10, the type `0` at the entry ESP - 0xc — the slot the second `CALL`
then covers with its return word `0x47d067` — the value at the entry ESP - 8, which the
second push writes again, and the saved `ESI` at the entry ESP - 4. The words of the
registry write are on the stack and cleaned by that callee (`ret 0x10`), the value word
of the store is cleaned by its callee (`ret 4`) and this function's own `RET` is plain
over the return word.

`FUN_004f5200` (0x4f5200..0x4f5214, `build/gaps/functions.tsv` on 2026-12-08) is
`PUSH EBP` / `MOV EBP,ESP` / `MOV EAX,[EBP+0x8]` / `MOV [DAT_0072da5c],EAX` /
`POP EBP` / `RET 0x4`, so the value it is handed lands in the Blended Shadows flag
[lighting.md](lighting.md) and [stubs.md](stubs.md) describe and nothing of that store
shows in this function. The two strings are the ones the image holds at those addresses
(read out of the loaded image on 2026-12-08): `Diablo II` and `Blended Shadows`.
`XrefsTo 0x47d040` lists no reference.

`tools/emu/blended_shadows_value_set.py` runs it:

    cd tools/emu && .venv/bin/python blended_shadows_value_set.py --exe /path/to/game.exe --mutation-check

It hooks `0x4150e0` with the 4 stack words its `ret 0x10` pops and `0x4f5200` with the
1 its `ret 4` pops, and answers each with one word of the case, the two answers
differing; the hooks read the four words, the argument of the store, the two record
registers `ECX` and `EAX`, `ESI` and the rest from the emulated stack. It compares the
two events, the 0x40 bytes of stack at the entry ESP - 0x20 (the saved `ESI`, the value,
the return word `0x47d067`, the value name, the key, the return word `0x47d05b`, the
return word `emu.call` pushed, with the words below and above as decoys), the 0x20
bytes under that frame, the 0x140 bytes of the options object, which keeps its pattern
and the value at +0x124, the 0x20 bytes around `DAT_0072da5c`, which the store writes
and this function leaves, the registers, the `ESP` the `RET` leaves and
`EIP == emu.RET_MAGIC`. The expectations come from the case tuple before the run. Its
fixed cases put the option value on 0, on 1, on 2, on `0x7fffffff`, on `0x80000000`, on
`0xffffffff`, on `0x0000ffff`, on `0xffff0000` and on two values beside them; the
random cases draw it at random, one on an edge once out of five times.
`--mutation-check` plants one defect at a time in the model — the two calls and their
words, the offset the value is read at, the frame slots and the two return sites, the
answers, the registers, the `ESP` and the three sentinels — and the run prints one
`caught` line per mutant; the count is the number of `caught` lines the command prints,
not a hand count.