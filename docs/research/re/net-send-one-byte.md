# SOURCE: a one-byte 0x6a send — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-08, read from
the local disassembly. `FUN_00478010` builds a one-byte packet in its own frame and
hands it to the raw send `FUN_0052ae50`, which [net-join.md](net-join.md) lists as
`send(len, flag, buf)` and whose own `CMP DX,0x204` reads `[ebp+0x8]` as the length
against the largest packet; that callee has no names.tsv row and is cited by
address. The two dwords it adds 1 to are the pair the C->S senders read and write
together, and none of those functions has a names.tsv row either. Re-check with
`tools/ghidra/fn.py <address>`. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00478010` | `net_send_0x6a` | The frame is `PUSH EBP` / `MOV EBP,ESP`, so `EBP` is the entry ESP - 4 and the local byte sits at the entry ESP - 5; `PUSH ECX` keeps the caller's `ECX` in the frame at the entry ESP - 8, which the local store then covers in its top byte, and `MOV ESP,EBP` drops that slot again without reading it. `LEA EAX,[EBP-0x1]` takes the address of that byte, and the frame pushes it as a pointer (not a copy of the byte) together with the flag `0` and the length `1`, so the callee receives length `1` at `[ebp+0x8]`, flag `0` at `[ebp+0xc]` and the buffer at `[ebp+0x10]` — three stack words, cleaned by the callee (`ret 0xc`). `MOV byte ptr [EBP-0x1],0x6a` fills the byte after the pushes and before the call. Then `ADD dword ptr [DAT_007a6af8],0x1` and `ADD dword ptr [DAT_007a6b00],0x1` each add 1 in place, with no flag of the first read by the second, so a counter at `0xffffffff` wraps to 0. `POP EBP` and the plain `RET` leave the entry ESP + 4, and the answer of the send is not used: `EAX` comes back as the send left it. `XrefsTo 0x478010` on 2026-12-08 lists no reference, and `build/gaps/functions.tsv` on 2026-12-08 counts 0 callers and 1 callee. Run: `cd tools/emu && .venv/bin/python net_send_0x6a.py --exe /path/to/game.exe --mutation-check` | not compared |

## The reading

`FUN_00478010` (0x478010..0x478036, 39 bytes, read 2026-12-08 with `Disasm`) is

    00478010  PUSH EBP                       ; 55
    00478011  MOV EBP,ESP                    ; 8b ec
    00478013  PUSH ECX                       ; 51
    00478014  LEA EAX,[EBP - 0x1]            ; 8d 45 ff
    00478017  PUSH EAX                       ; 50            the buffer, a pointer
    00478018  PUSH 0x0                       ; 6a 00         the flag
    0047801a  PUSH 0x1                       ; 6a 01         the length
    0047801c  MOV byte ptr [EBP - 0x1],0x6a  ; c6 45 ff 6a
    00478020  CALL 0x0052ae50                ; e8 2b 2e 0b 00
    00478025  ADD dword ptr [0x007a6af8],0x1 ; 83 05 f8 6a 7a 00 01
    0047802c  ADD dword ptr [0x007a6b00],0x1 ; 83 05 00 6b 7a 00 01
    00478033  MOV ESP,EBP                    ; 8b e5
    00478035  POP EBP                        ; 5d
    00478036  RET                            ; c3

`DumpBytes 0x478010 0x478037` (2026-12-08) gives the 39 bytes

    55 8b ec 51 8d 45 ff 50 6a 00 6a 01 c6 45 ff 6a e8 2b 2e 0b 00
    83 05 f8 6a 7a 00 01 83 05 00 6b 7a 00 01 8b e5 5d c3

The frame from the entry `ESP` down is: `RET_MAGIC` at the entry word, the saved
`EBP` at the entry ESP - 4, the saved `ECX` at the entry ESP - 8, the buffer word
(the address of the entry ESP - 5) at the entry ESP - 12, the flag `0` at the entry
ESP - 16, the length `1` at the entry ESP - 20 and the return word the `CALL`
leaves at the entry ESP - 24; the local byte `0x6a` at the entry ESP - 5 is the top
byte of the saved `ECX` slot, so that word comes back as `ECX & 0x00ffffff` with
`0x6a` above it, and `MOV ESP,EBP` leaves it unread. `EBX`, `ECX`, `EDX`, `ESI` and
`EDI` are not written by the instructions of this function, the `PUSH ECX` slot is
dropped unread by `MOV ESP,EBP`, and what comes back in `ECX` is therefore what the
callee left there.

The two counters are 8 bytes apart, `DAT_007a6af8` and `DAT_007a6b00`; `XrefsTo` on
2026-12-08 lists both as read and written at `0x477ec1`/`0x477ec8` (the site
`0x477dd0`, the symbol `d2d_c2s_ping`), `0x477d8d`/`0x477d94` (`0x477ca0`),
`0x477db5`/`0x477dbc` (`0x477da0`), `0x477efa`/`0x477f01` (`0x477ee0`),
`0x477fef`/`0x477ff6` (the site `0x477f70`, the symbol `d2d_c2s_join_request`),
`0x478289`/`0x478293` and `0x478308`/`0x47830e` (`0x4781d0`),
`0x47852e`/`0x478534` (`FUN_00478350`, the C->S packet sender
[net-packets.md](net-packets.md) describes) and this site at `0x478025`/`0x47802c`;
none of those functions has a names.tsv row. `XrefsTo 0x478010` lists no reference.

`tools/emu/net_send_0x6a.py` runs it:

    cd tools/emu && .venv/bin/python net_send_0x6a.py --exe /path/to/game.exe --mutation-check

It hooks `0x52ae50` with the 3 stack words its `ret 0xc` pops and answers it with
one word of the case, recording the length, the flag, the buffer and the byte at
that buffer as the hook reads them from the emulated stack, the `ESP` it is entered
at against the entry `ESP`, the return address it reads from the stack and the
registers it finds. It compares that event, the 0x40-byte image region at
`0x7a6af0` (the two counters at +0x8 and +0x10 with the dwords beside them as
decoys), the 0x40 bytes of stack at the entry ESP - 0x20, the 0x20 bytes under
that frame, a heap buffer that keeps its pattern, `EAX` and the registers the frame
keeps, the `ESP` the `RET` leaves and `EIP == emu.RET_MAGIC`. The expectations come
from the case tuple before the run. Its fixed cases put the two counters on 0, on 1,
on `0xffffffff` where the add wraps to 0, one at a time on `0x80000000` and on
`0x7fffffff`, and on two values that differ, with an incoming `ECX` whose top byte
is `0x6a` once and is not otherwise; the random cases draw each counter at random,
one of them 0 or on an edge once out of five times, and an `ECX` with that top byte
once out of five times. `--mutation-check` plants one defect at a time in the
model — the call and its three arguments, the byte store and the byte it lands on,
the two adds, each word of the frame, the answer, the registers, the `ESP` and the
heap sentinel — and the run prints one `caught` line per mutant; the count is the
number of `caught` lines the command prints, not a hand count.