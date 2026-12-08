# SOURCE: the Resolution option write and its mode tail call — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-08, read from the
local disassembly. `FUN_0047d0a0` takes the option value out of the object `ECX` names,
hands it to the registry write [ui-module-frontier.md](ui-module-frontier.md) documents
for the automap option setters under the value name `Resolution`, and then leaves
through a tail call to the resolution mode setter with the mode that a second read of
the same field selects. Neither callee has a names.tsv row and both are cited by
address. Re-check with `tools/ghidra/fn.py <address>`. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047d0a0` | `resolution_value_and_mode_set` | `PUSH ESI` keeps the caller's `ESI` at the entry ESP - 4 and `MOV ESI,ECX` takes the options object, whose dword at `+0x124` is the value. The frame pushes that value and then three immediate words, so the registry write `FUN_004150e0` is entered with four stack words — the key `0x6cc8b8` (`Diablo II`), the value name `0x6cc8ac` (`Resolution`), the type `0` and the value, at `[ebp+0x8]` .. `[ebp+0x14]` in that order — which the callee cleans (`ret 0x10` at `0x41515d`). `CMP dword ptr [ESI + 0x124],0x0` reads that dword again after the call, `MOV ECX,0x2` and `XOR ECX,ECX` behind the `JNZ` leave `ECX` at 2 when the read is not zero and at 0 when it is, and `JMP 0x44ba20` leaves through it: a tail call pushes no word, so `POP ESI` and the `JMP` meet the entry `ESP` again and the mode setter answers to the caller of this function. `EAX` comes back as the tail callee left it, `ECX` as the `JNZ`/`XOR` pair left it — the mode, not the object — and `ESI` as `POP ESI` restored it. The `CALL` leaves its return word `0x47d0bb` at the entry ESP - 0x18 and the function writes no memory of its own. `XrefsTo 0x47d0a0` on 2026-12-08 lists no reference, and `build/gaps/functions.tsv` on 2026-12-08 counts 0 callers and 2 callees. Run: `cd tools/emu && .venv/bin/python resolution_value_and_mode_set.py --exe /path/to/game.exe --mutation-check` | not compared |

## The reading

`FUN_0047d0a0` (0x47d0a0..0x47d0d0, 49 bytes, read 2026-12-08 with `Disasm`) is

    0047d0a0  PUSH ESI                        ; 56
    0047d0a1  MOV ESI,ECX                     ; 8b f1
    0047d0a3  MOV EAX,dword ptr [ESI + 0x124] ; 8b 86 24 01 00 00
    0047d0a9  PUSH EAX                        ; 50
    0047d0aa  PUSH 0x0                        ; 6a 00
    0047d0ac  PUSH 0x6cc8ac                   ; 68 ac c8 6c 00
    0047d0b1  PUSH 0x6cc8b8                   ; 68 b8 c8 6c 00
    0047d0b6  CALL 0x004150e0                 ; e8 25 80 f9 ff
    0047d0bb  CMP dword ptr [ESI + 0x124],0x0 ; 83 be 24 01 00 00 00
    0047d0c2  MOV ECX,0x2                     ; b9 02 00 00 00
    0047d0c7  POP ESI                         ; 5e
    0047d0c8  JNZ 0x0047d0cc                  ; 75 02
    0047d0ca  XOR ECX,ECX                     ; 33 c9
    0047d0cc  JMP 0x0044ba20                  ; e9 4f e9 fc ff

`DumpBytes 0x47d0a0 0x47d0d1` (2026-12-08) gives the 49 bytes

    56 8b f1 8b 86 24 01 00 00 50 6a 00 68 ac c8 6c 00 68 b8 c8 6c 00
    e8 25 80 f9 ff 83 be 24 01 00 00 00 b9 02 00 00 00 5e 75 02 33 c9
    e9 4f e9 fc ff

The frame from the entry `ESP` down is: the return word `0x47d0bb` the `CALL` leaves at
the entry ESP - 0x18, the key at the entry ESP - 0x14, the value name at the entry ESP
- 0x10, the type `0` at the entry ESP - 0xc, the value at the entry ESP - 8 and the
saved `ESI` at the entry ESP - 4. The four words of the registry write are on the stack
and cleaned by that callee (`ret 0x10`); the tail call adds no word, so its callee
cleans the return word `emu.call` pushed with its own `RET`, and the mode `0x44ba20`
gives its answer back to the caller of this function rather than to `0x47d0cc`.

`0x44ba20` has no names.tsv row and is cited by address. `Disasm 0x44ba20 0x44ba80`
(2026-12-08) shows `PUSH ESI` / `MOV ESI,ECX` / `CALL 0x4f5160` / `CMP ESI,EAX` /
`JZ 0x44bac5`, then `MOV EAX,ESI` / `SUB EAX,0x0` / `JZ 0x44ba5c` and `SUB EAX,0x2` /
`JNZ 0x44ba7c`: the arm for `ESI` 0 stores `0x280` at `DAT_0071146c`, `0x1e0` at
`DAT_00711470` and `0` at `DAT_007a5218`, the arm for `ESI` 2 stores `0x320`, `0x258`
and `1`. Those six dwords are what this function reaches only through the tail call, and
the oracle watches them as sentinels. The two strings are the ones the image holds at
those addresses (read out of the loaded image on 2026-12-08): `Diablo II` at
`0x6cc8b8` and `Resolution` at `0x6cc8ac`. `XrefsTo 0x47d0a0` lists no reference.

`tools/emu/resolution_value_and_mode_set.py` runs it:

    cd tools/emu && .venv/bin/python resolution_value_and_mode_set.py --exe /path/to/game.exe --mutation-check

It hooks `0x4150e0` with the 4 stack words its `ret 0x10` pops and `0x44ba20` with the
0 the `JMP` pushes, and answers each with one word of the case, the two answers
differing; the hooks read the four words, the mode `ECX` carries, the return word each
call reads and the registers from the emulated stack. The registry hook also stores its
answer at the field the function reads a second time, so the two reads differ and the
mode the model expects is the answer, not the value that was pushed; the fixed cases
carry a case for each combination of the two reads being zero or not. It compares the
two events, the 0x40 bytes of stack at the entry ESP - 0x20 (the saved `ESI`, the
value, the type, the value name, the key, the return word `0x47d0bb`, the return word
`emu.call` pushed, with the words below and above as decoys), the 0x20 bytes under that
frame, the 0x140 bytes of the options object, the 0x20 bytes around `DAT_0071146c` and
the 0x20 bytes around `DAT_007a5218`, which the mode setter writes and this function
leaves, the registers, the `ESP` the tail callee's `RET` leaves and
`EIP == emu.RET_MAGIC`. The expectations come from the case tuple before the run. Its
fixed cases put the option value on 0, on 1, on 2, on `0x7fffffff`, on `0x80000000`, on
`0xffffffff`, on `0x0000ffff`, on `0xffff0000` and on a value beside them, each with a
registry answer of 0 or not; the random cases draw both at random, an edge once out of
five times and a zero registry answer once out of three. `--mutation-check` plants one
defect at a time in the model — the two calls and their words, the mode and the
registers the tail call carries, the frame slots and the return site, the answers, the
registers, the `ESP` and the four sentinels — and the run prints one `caught` line per
mutant; the count is the number of `caught` lines the command prints, not a hand count.