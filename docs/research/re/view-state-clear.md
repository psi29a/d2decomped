# SOURCE: the view state globals clear — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-08, read from
the local disassembly. `FUN_00476af0` sits among the View.cpp rows of names.tsv
(`view_scroll_reset` at `0x476140`, `view_create` at `0x476b10`, `view_free` at
`0x475fd0`) and between them in address order. It reads nothing: the three dwords
it zeroes have no names.tsv row, and the functions that read or write them
elsewhere — `0x476a80`, `0x476ac0`, `0x476bc0` and `0x476d40` — have none either,
so each is cited by address. Re-check with
`tools/ghidra/fn.py <address>`. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00476af0` | `view_state_globals_clear` | Nothing is passed in: the function takes no stack word and no register, and the plain `RET` pops the caller's return word, so the ESP the call leaves is the entry ESP + 4. `XOR EAX,EAX` gives a zero that the three `MOV dword ptr [...],EAX` store in turn, at `DAT_007b9534`, at `DAT_007b9538` and at `DAT_007b8d20`, and those three dwords are the only memory the function writes: the dword at `0x7b953c`, which `view_create` (`FUN_00476b10`) asserts, keeps its value. `EBX`, `ECX`, `EDX`, `ESI`, `EDI` and `EBP` come back as they went in, there is no frame to push or pop, and `EAX` comes back 0 whatever it held on entry. `XrefsTo 0x476af0` on 2026-12-08 lists one reference, the word at `0x4ccf04` (`[UNCONDITIONAL_CALL] in (no func)`), and `build/gaps/functions.tsv` on 2026-12-08 counts 0 callers and 0 callees. Run: `cd tools/emu && .venv/bin/python view_state_globals_clear.py --exe /path/to/game.exe --mutation-check` | not compared |

## The reading

`FUN_00476af0` (0x476af0..0x476b01, 18 bytes, read 2026-12-08 with `Disasm`) is

    00476af0  XOR EAX,EAX                     ; 33 c0
    00476af2  MOV dword ptr [0x007b9534],EAX  ; a3 34 95 7b 00
    00476af7  MOV dword ptr [0x007b9538],EAX  ; a3 38 95 7b 00
    00476afc  MOV dword ptr [0x007b8d20],EAX  ; a3 20 8d 7b 00
    00476b01  RET                             ; c3

`DumpBytes 0x476af0 0x476b02` (2026-12-08) gives the 18 bytes

    33 c0 a3 34 95 7b 00 a3 38 95 7b 00 a3 20 8d 7b 00 c3

The three `A3` stores are the short form `MOV dword ptr [imm32], EAX`: the zero is
written to the image, not to the stack, and the order of the three is the order of
the addresses in the listing, `0x7b9534`, then `0x7b9538`, then `0x7b8d20`. With
no `PUSH` and no frame pointer the call leaves `ESP` at the entry `ESP` + 4, which
is the whole of the stack effect.

`XrefsTo 0x7b9534` (2026-12-08) lists the reads at `0x476ac0` and `0x476c0c` and
the writes at `0x476ab0`, `0x476af2` and `0x476d85`, `XrefsTo 0x7b9538` the reads
at `0x476acc`, `0x476c1a` and `0x476e0b` and the writes at `0x476af7`, `0x476d8a`
and `0x476df6`, and `XrefsTo 0x7b8d20` the reads at `0x476ad3` and `0x476c1f` and
the writes at `0x476afc`, `0x476d8f` and `0x476e18`. The sites outside this
function fall in `0x476a80`, `0x476ac0`, `0x476bc0` and `0x476d40`, none of which
has a names.tsv row.

`tools/emu/view_state_globals_clear.py` runs it:

    cd tools/emu && .venv/bin/python view_state_globals_clear.py --exe /path/to/game.exe --mutation-check

The oracle has no callee to hook, so each case only sets memory and registers and
compares what comes back: the two 0x40-byte image regions at `0x7b9510` (`DAT_007b9534`
at +0x24, `DAT_007b9538` at +0x28, with `DAT_007b953c`, `DAT_007b9540` and
`DAT_007b9544` inside the region) and at `0x7b8d00` (`DAT_007b8d20` at +0x20), the
0x40 bytes below the entry `ESP`, the 0x40 bytes at and above it (whose first dword
is the return word `emu.call` pushes), a heap buffer that keeps its pattern, the six
registers kept, `EAX`, the `ESP` the `RET` leaves and `EIP == emu.RET_MAGIC`. The
expectations are built from the case tuple before the run. Its fixed cases put the
three dwords on 0 (a case with a write that changes nothing), on 1 and on
`0xffffffff` together, one at a time on `0x80000000` and on `0x7fffffff`, on the
largest positive value and on three values that differ, each with an incoming `EAX`
that is not 0; the random cases draw each dword at random, one of them 0 or on an
edge once out of five times. `--mutation-check` plants one defect at a time in the
model — a dropped store, a store that takes the incoming `EAX`, a store at a
sibling offset, a store at the neighbouring dword, a stale or first-global `EAX`,
each of the six registers, a write on either stack window, a cleared return word and
a written heap sentinel — and the run prints one `caught` line per mutant; the count
is the number of `caught` lines the command prints, not a hand count.