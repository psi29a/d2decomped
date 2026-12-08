# SOURCE: option value stores into the options object — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were free on 2026-12-08, read from the local
disassembly. Both functions take an options object in `ECX`, run a plain-`RET` getter of
an automap option global and copy the answer into the dword at object `+0x124` — the
field [blended-shadows-value.md](blended-shadows-value.md) and
[resolution-value-and-mode.md](resolution-value-and-mode.md) read on the option setters.
Re-check with `tools/ghidra/fn.py <address>`. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047d480` | `automap_centers_field_store` | `PUSH ESI` keeps the caller's `ESI` at the entry ESP - 4 and `MOV ESI,ECX` takes the options object. `CALL 0x457740` runs `automap_centers_value_get` (`MOV EAX,dword ptr [0x007113e0]` then a plain `RET`) with no stack argument, so the callee pops none, and `MOV dword ptr [ESI + 0x124],EAX` copies that answer into the field at `+0x124` — a field copy, not a pointer store. `POP ESI` and the plain `RET` leave the entry ESP + 4; `EAX` comes back as the callee left it, the store leaves it alone, `ECX` as the object and `ESI` as it went in. The `CALL` leaves its return word `0x47d488` at the entry ESP - 8. There is no branch and the field is the only write. `XrefsTo 0x47d480` on 2026-12-08 lists no reference, and `build/gaps/functions.tsv` on 2026-12-08 counts 0 callers and 1 callee; `names.tsv` 00457740 and [ui-module-frontier.md](ui-module-frontier.md) already cite this address as that getter's one caller. Run: `cd tools/emu && .venv/bin/python automap_centers_field_store.py --exe /path/to/game.exe --mutation-check` | not compared |
| `FUN_0047d4a0` | `automap_party_field_store` | The same six instructions on the other getter: `PUSH ESI`, `MOV ESI,ECX` the options object, `CALL 0x4577b0` — `MOV EAX,dword ptr [0x007113e4]` then a plain `RET`, no names.tsv row, cited by address — with no stack argument so the callee pops none, then `MOV dword ptr [ESI + 0x124],EAX` copies that answer into the field at `+0x124`, a field copy and not a pointer store. `POP ESI` and the plain `RET` leave the entry ESP + 4, `EAX` as the callee left it, `ECX` as the object and `ESI` as it went in; the `CALL` leaves its return word `0x47d4a8` at the entry ESP - 8. There is no branch and the field is the only write. `DAT_007113e4` is the `AutoMap Party` value `automap_party_value_set` (`FUN_004577c0`, [ui-module-frontier.md](ui-module-frontier.md)) fills, and the getter `0x4577b0` sits before that setter the way `automap_centers_value_get` sits before `automap_centers_value_set`. `XrefsTo 0x47d4a0` on 2026-12-08 lists no reference, and `build/gaps/functions.tsv` on 2026-12-08 counts 0 callers and 1 callee. Run: `cd tools/emu && .venv/bin/python automap_party_field_store.py --exe /path/to/game.exe --mutation-check` | not compared |

## The reading of `FUN_0047d480`

`FUN_0047d480` (0x47d480..0x47d48f, 16 bytes, read 2026-12-08 with `Disasm`) is

    0047d480  PUSH ESI                        ; 56
    0047d481  MOV ESI,ECX                     ; 8b f1
    0047d483  CALL 0x00457740                 ; e8 b8 a2 fd ff
    0047d488  MOV dword ptr [ESI + 0x124],EAX ; 89 86 24 01 00 00
    0047d48e  POP ESI                         ; 5e
    0047d48f  RET                             ; c3

`DumpBytes 0x47d480 0x47d4b0` (2026-12-08) gives the 16 bytes

    56 8b f1 e8 b8 a2 fd ff 89 86 24 01 00 00 5e c3

The frame from the entry `ESP` down is the return word `0x47d488` the `CALL` leaves at
the entry ESP - 8 and the saved `ESI` at the entry ESP - 4; the getter takes no argument,
so nothing else is pushed and the plain `RET` of this function runs over the return word
`emu.call` pushed. `FUN_00457740` is `automap_centers_value_get`
([ui-module-frontier.md](ui-module-frontier.md), `names.tsv` 00457740): `Disasm 0x457740
0x457760` on 2026-12-08 shows `MOV EAX,dword ptr [0x007113e0]` then `RET`, five bytes and
padding after them, so the hook of it pops no word and `DAT_007113e0` — the `AutoMap
Centers` value `automap_centers_value_set` fills — is what the field takes. `XrefsTo
0x47d480` lists no reference.

`tools/emu/automap_centers_field_store.py` runs it:

    cd tools/emu && .venv/bin/python automap_centers_field_store.py --exe /path/to/game.exe --mutation-check

It hooks `0x457740` with the 0 words the plain `RET` leaves for the caller and answers
with one word of the case; the hook reads the `ESP` it was entered at, the return word on
the stack and the seven registers from the emulated state. Each case also carries the
dword the field holds before the call, different from the answer, so a dropped store, a
store at the wrong offset, a zero store and a pointer store each differ from the answer.
It compares the call event, the 0x40 bytes of stack at the entry ESP - 0x20 (the saved
`ESI`, the return word `0x47d488`, the return word `emu.call` pushed, with the words below
and above as decoys), the 0x20 bytes under that frame, the 0x140 bytes of the options
object, the 0x20 bytes around `DAT_007113e0`, which the getter reads and this function
leaves, the registers, the `ESP` the `RET` leaves and `EIP == emu.RET_MAGIC`. The
expectations come from the case tuple before the run. Its fixed cases put the answer on
0, on 1, on 2, on `0x7fffffff`, on `0x80000000`, on `0xffffffff`, on `0x0000ffff`, on
`0xffff0000` and on a value beside them; the random cases draw it at random, one on an
edge once out of five times. `--mutation-check` plants one defect at a time in the model
— the call and its registers, the store and the word the field takes, the answer, the
registers, the frame slots, the `ESP` and the three sentinels — and the run prints one
`caught` line per mutant; the count is the number of `caught` lines the command prints,
not a hand count.
## The reading of `FUN_0047d4a0`

`FUN_0047d4a0` (0x47d4a0..0x47d4af, 16 bytes, read 2026-12-08 with `Disasm`) is

    0047d4a0  PUSH ESI                        ; 56
    0047d4a1  MOV ESI,ECX                     ; 8b f1
    0047d4a3  CALL 0x004577b0                 ; e8 08 a3 fd ff
    0047d4a8  MOV dword ptr [ESI + 0x124],EAX ; 89 86 24 01 00 00
    0047d4ae  POP ESI                         ; 5e
    0047d4af  RET                             ; c3

`DumpBytes 0x47d480 0x47d4b0` (2026-12-08) gives the 16 bytes

    56 8b f1 e8 08 a3 fd ff 89 86 24 01 00 00 5e c3

and the same dump shows the 11 bytes at 0x47d490 between the two — `Disasm 0x47d490
0x47d4a0` (2026-12-08) reads them as `MOV ECX,dword ptr [ECX + 0x124]` then `JMP
0x004577c0`, the `automap_party_value_set` setter — and five `cc` padding bytes before
0x47d4a0. The frame is the one above: the return word `0x47d4a8` at the entry ESP - 8 and
the saved `ESI` at the entry ESP - 4, the getter taking no argument. `Disasm 0x4577b0
0x4577d0`
(2026-12-08) shows the callee as `MOV EAX,dword ptr [0x007113e4]` then `RET`, the same
five bytes and padding as `0x457740` on the dword above it, so its hook pops no word.
`XrefsTo 0x47d4a0` lists no reference.

`tools/emu/automap_party_field_store.py` runs it:

    cd tools/emu && .venv/bin/python automap_party_field_store.py --exe /path/to/game.exe --mutation-check

It hooks `0x4577b0` with the 0 words its plain `RET` leaves and answers with one word of
the case, and it watches the same regions as the twin's oracle: the call event, the
0x40 bytes of stack at the entry ESP - 0x20, the 0x20 bytes under that frame, the 0x140
bytes of the options object, the 0x20 bytes around `DAT_007113e4`, the registers, the
`ESP` the `RET` leaves and `EIP == emu.RET_MAGIC`. The expectations come from the case
tuple before the run, the fixed cases put the answer on 0, on 1, on 2, on `0x7fffffff`,
on `0x80000000`, on `0xffffffff`, on `0x0000ffff`, on `0xffff0000` and on a value beside
them, and `--mutation-check` plants one defect at a time in the model — the call and its
registers, the store and the word the field takes, the answer, the registers, the frame
slots, the `ESP` and the three sentinels — printing one `caught` line per mutant; the
count is the number of `caught` lines the command prints, not a hand count.
