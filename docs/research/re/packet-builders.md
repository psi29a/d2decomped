# SOURCE: packet builders that hand a buffer to the C->S sender — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-08, read from the
local disassembly. `FUN_00478640` fills the first 9 bytes of a 12-byte local buffer
from `ECX`, `EDX` and three stack words, then hands the buffer to the C->S packet
sender `FUN_00478350` with the length in `EDI` — the sender [net-packets.md](net-packets.md)
describes, which has no names.tsv row and is cited by address. Re-check with
`tools/ghidra/fn.py <address>`. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00478640` | `packet_send_9b` | The frame is `PUSH EBP` / `MOV EBP,ESP`, so `EBP` is the entry ESP - 4 and the three stack words sit at the entry ESP + 4, + 8 and + 0xc; `SUB ESP,0xc` opens a 12-byte local buffer at the entry ESP - 0x10 and `PUSH EDI` keeps the caller's `EDI` at the entry ESP - 0x14. Five stores fill the first 9 bytes of the buffer: `MOV byte ptr [EBP-0xc],CL` puts the low byte of `ECX` at + 0, `MOV word ptr [EBP-0xb],DX` puts the low word of the incoming `EDX` at + 1 (the `MOV CX,[EBP+0xc]` just before it writes `CX`, not `DX`), and `MOV word ptr [EBP-0x9],AX`, `MOV word ptr [EBP-0x7],CX` and `MOV word ptr [EBP-0x5],DX` put the low words of the three arguments at + 3, + 5 and + 7, so the high words of the three arguments and the last 3 bytes of the buffer stay as they were. `LEA EAX,[EBP-0xc]` takes the address of the buffer and `PUSH EAX` passes it as a pointer, not as a copy of the bytes, and `MOV EDI,0x9` sets the length the sender reads. `CALL 0x478350` takes the buffer as one stack word, cleaned by the callee (`ret 4` at `0x478540`), which is what lets the `POP EDI` that follows read the entry ESP - 0x14 slot rather than the pushed pointer; `MOV ESP,EBP` / `POP EBP` / `RET 0xc` then leave the entry ESP + 0x10. The answer of the sender is not used, so `EAX` comes back as the sender left it, `EDI` comes back as the `PUSH EDI` / `POP EDI` pair left it, and `ECX` and `EDX` come back with the low words the two `MOV`s put in. The function has no branch. `XrefsTo 0x478640` on 2026-12-08 lists no reference, and `build/gaps/functions.tsv` on 2026-12-08 counts 0 callers and 1 callee. Run: `cd tools/emu && .venv/bin/python packet_send_9b.py --exe /path/to/game.exe --mutation-check` | not compared |

## The reading

`FUN_00478640` (0x478640..0x47867a, 59 bytes, read 2026-12-08 with `Disasm`) is

    00478640  PUSH EBP                        ; 55
    00478641  MOV EBP,ESP                     ; 8b ec
    00478643  SUB ESP,0xc                     ; 83 ec 0c
    00478646  MOV AX,word ptr [EBP + 0x8]     ; 66 8b 45 08
    0047864a  PUSH EDI                        ; 57
    0047864b  MOV word ptr [EBP - 0x9],AX     ; 66 89 45 f7
    0047864f  MOV byte ptr [EBP - 0xc],CL     ; 88 4d f4
    00478652  MOV CX,word ptr [EBP + 0xc]     ; 66 8b 4d 0c
    00478656  MOV word ptr [EBP - 0xb],DX     ; 66 89 55 f5
    0047865a  MOV DX,word ptr [EBP + 0x10]    ; 66 8b 55 10
    0047865e  LEA EAX,[EBP + -0xc]            ; 8d 45 f4
    00478661  PUSH EAX                        ; 50
    00478662  MOV EDI,0x9                     ; bf 09 00 00 00
    00478667  MOV word ptr [EBP - 0x7],CX     ; 66 89 4d f9
    0047866b  MOV word ptr [EBP - 0x5],DX     ; 66 89 55 fb
    0047866f  CALL 0x00478350                 ; e8 dc fc ff ff
    00478674  POP EDI                         ; 5f
    00478675  MOV ESP,EBP                     ; 8b e5
    00478677  POP EBP                         ; 5d
    00478678  RET 0xc                         ; c2 0c 00

`DumpBytes 0x478640 0x47867b 0x3b 478640.txt` (2026-12-08) gives the 59 bytes

    55 8b ec 83 ec 0c 66 8b 45 08 57 66 89 45 f7 88 4d f4 66 8b 4d 0c
    66 89 55 f5 66 8b 55 10 8d 45 f4 50 bf 09 00 00 00 66 89 4d f9
    66 89 55 fb e8 dc fc ff ff 5f 8b e5 5d c2 0c 00

The frame from the entry `ESP` down is: the `CALL` return word `0x478674` at the
entry ESP - 0x1c, the buffer pointer (the address of the entry ESP - 0x10) at the
entry ESP - 0x18, the saved `EDI` at the entry ESP - 0x14 and the 12 bytes of the
local buffer at the entry ESP - 0x10; above it the saved `EBP` at the entry ESP - 4
and the three argument words at the entry ESP + 4, + 8 and + 0xc. The buffer takes
`CL` at + 0, the low word of the incoming `EDX` at + 1, the low word of the first
argument at + 3, the low word of the second at + 5 and the low word of the third at
+ 7, so 9 bytes of the 12 are written and the 3 at the end are left as they were.
The arguments are on the stack and cleaned by this function (`ret 0xc`), while the
buffer word it pushes is cleaned by the callee (`ret 4`).

The sender `FUN_00478350` (0x478350..0x478542, `build/gaps/functions.tsv` on
2026-12-08: 135 callers, 11 callees) ends on `MOV ESP,EBP` / `POP EBP` / `RET 0x4`
at `0x47853d`, so it pops the one stack word this function pushes; without that
cleanup the `POP EDI` above would read the pushed pointer instead of the saved `EDI`.
`XrefsTo 0x478640` lists no reference.

`tools/emu/packet_send_9b.py` runs it:

    cd tools/emu && .venv/bin/python packet_send_9b.py --exe /path/to/game.exe --mutation-check

It hooks `0x478350` with the 1 stack word its `ret 4` pops and answers it with one
word of the case, recording the buffer pointer the callee receives, the 12 bytes at
that buffer, `EDI`, the `ESP` it is entered at against the entry `ESP`, the return
address it reads from the stack and the registers it finds as the hook reads them
from the emulated stack. It compares that event, the 0x40 bytes of stack at the entry
ESP - 0x20 (the return word, the pointer, the saved `EDI`, the 12 bytes of the buffer,
the saved `EBP`, the return word `emu.call` pushed and the three argument words, with
the dwords below and above as decoys), the 0x20 bytes under that frame, a heap block
that keeps its pattern, `EAX` and the registers, the `ESP` the `RET 0xc` leaves and
`EIP == emu.RET_MAGIC`. The expectations come from the case tuple before the run. Its
fixed cases run the opcode byte over `0x00..0x0f` and then take it and the words on
`0x7f` / `0x80` and `0x7fff` / `0x8000` and on `0xfe` / `0xff` / `0xffff`, with
arguments whose high words differ from the words that reach the buffer; the random
cases draw three arguments, one of them 0 or on an edge once out of five times, random
registers and an opcode byte on an edge once out of five times. `--mutation-check`
plants one defect at a time in the model — the call and its length, the pointer it
pushes, each of the five stores and their sources, the width of the last one, the
bytes the stores leave alone, each word of the frame, the answer, the registers, the
`ESP` and the two sentinels — and the run prints one `caught` line per mutant; the
count is the number of `caught` lines the command prints, not a hand count.