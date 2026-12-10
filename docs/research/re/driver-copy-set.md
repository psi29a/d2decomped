# SOURCE: the two-dword driver set of 1 — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-08, read from
the local disassembly. `FUN_004776e0` writes `DAT_00712ccc`, the light path's
driver copy that `driver_option` (`FUN_00477730`) returns and `driver_is_3d`
(`FUN_00477750`) tests against 3 (both rows of names.tsv, the reading in
[video-drivers.md](video-drivers.md) "The lighting copy" and [bugs.md](bugs.md)
#106); the name of the row below takes the value 1 from that documented window
value. Its second dword, `DAT_007bb38c`, has no other reference. Its only caller
has no names.tsv row and is cited by address. Re-check with
`tools/ghidra/fn.py <address>`. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004776e0` | `driver_copy_set_one` | Nothing is passed in: the function takes no stack word and no register, and the plain `RET` pops the caller's return word, so the ESP the call leaves is the entry ESP + 4. `MOV EAX,0x1` puts the constant 1 in `EAX` and the two short `MOV dword ptr [...],EAX` store it, in this order, at `DAT_00712ccc` and at `DAT_007bb38c`; those two dwords are the only memory the function writes, and the dwords beside them (`DAT_00712cc8`, `DAT_00712cd0`, `DAT_007bb388`, `DAT_007bb390`) keep their value. `EBX`, `ECX`, `EDX`, `ESI`, `EDI` and `EBP` come back as they went in, there is no frame to push or pop, and `EAX` comes back 1 whatever it held on entry. The value the function reads is none: it does not look at the driver copy before storing it. `XrefsTo 0x4776e0` on 2026-12-08 lists one call site, `0x44d766` in `FUN_0044d760`, and `build/gaps/functions.tsv` on 2026-12-08 counts 1 caller and 0 callees; `XrefsTo 0x7bb38c` on 2026-12-08 lists this one write and no read. Run: `cd tools/emu && .venv/bin/python driver_copy_set_one.py --exe /path/to/game.exe --mutation-check` | not compared |

## The reading

`FUN_004776e0` (0x4776e0..0x4776ef, 16 bytes, read 2026-12-08 with `Disasm`) is

    004776e0  MOV EAX,0x1                    ; b8 01 00 00 00
    004776e5  MOV dword ptr [0x00712ccc],EAX ; a3 cc 2c 71 00
    004776ea  MOV dword ptr [0x007bb38c],EAX ; a3 8c b3 7b 00
    004776ef  RET                            ; c3

`DumpBytes 0x4776e0 0x4776f0` (2026-12-08) gives the 16 bytes

    b8 01 00 00 00 a3 cc 2c 71 00 a3 8c b3 7b 00 c3

The two `A3` stores are the short form `MOV dword ptr [imm32], EAX`: the constant
is written to the image, not to the stack, `EAX` keeps 1 across them, and the order
of the two is the order in the listing. With no `PUSH` and no frame pointer the
call leaves `ESP` at the entry `ESP` + 4, which is the whole of the stack effect.

The call site `XrefsTo` gives is the tail jump of a 12-byte thunk
(`Disasm 0x44d760 0x44d770`, 2026-12-08):

    0044d760  CMP byte ptr [ECX + 0x8],0x0   ; the caller's argument byte
    0044d764  JZ 0x0044d76b
    0044d766  JMP 0x004776e0                 ; the tail jump to FUN_004776e0
    0044d76b  RET

So `FUN_004776e0` runs with the caller's `ECX` in place and the `JMP` pushed no
word: the `ECX` and the `[ECX+0x8]` byte the thunk tested are both left alone by
this function, which reads no register.

`tools/emu/driver_copy_set_one.py` runs it:

    cd tools/emu && .venv/bin/python driver_copy_set_one.py --exe /path/to/game.exe --mutation-check

There is no callee to hook, so each case only sets memory and registers and
compares what comes back: the two 0x40-byte image regions at `0x712cb0`
(`DAT_00712ccc` at +0x1c) and at `0x7bb370` (`DAT_007bb38c` at +0x1c), the 0x40
bytes below the entry `ESP`, the 0x40 bytes at and above it (whose first dword is
the return word `emu.call` pushes), a heap buffer that keeps its pattern, the six
registers kept, `EAX`, the `ESP` the `RET` leaves and `EIP == emu.RET_MAGIC`. The
expectations are built from the case tuple before the run. Its fixed cases put the
two dwords on 0, on 1 (the value stored), on `0xffffffff` (the case whose incoming
`EAX` is 1; the other cases hand it an `EAX` that is not 1), on the sign edges
`0x80000000` and on `0x7fffffff`, and on two values that differ; the random cases draw each dword at
random, one of them 0 or on an edge once out of five times, and an incoming `EAX`
of 1 once out of five times. `--mutation-check` plants one defect at a time in the
model — a dropped store, a store of 0, a store at a sibling offset, a store at the
neighbouring dword, an `EAX` of 0 or the incoming `EAX`, each of the six
registers, a write on either stack window, a cleared return word and a written
heap sentinel — and the run prints one `caught` line per mutant; the count is the
number of `caught` lines the command prints, not a hand count.