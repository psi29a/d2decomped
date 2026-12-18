# FUN_0045f730 — `unit_packet_enqueue`

The queue tail of the client packet handler: XrefsTo on 2026-12-17 finds one
caller, `FUN_0045f7b0`, at 0x45f884. That handler is the second-queue pass net_drain
(0x44c6e0, names.tsv) flushes; it looks a unit up with `FUN_00463990` and, for a
found one, zero-extends a word of its frame into EBX (`MOVZX EBX,word [EBP-0xc]`,
0x45f87d), pushes the packet record it was working with (the old EDI, so the pushed
word lands as this function's first stack argument) and moves the unit into EDI.
net-packets.md:52 cites this shape: an unknown unit's packet is dropped; a known
one is queued here and run later in the frame by `FUN_0045fa40`
(unit_packet_queue_drain).

    ECX/EDI   the unit (the handler's EDI survives into ECX at 0x45f734)
    EBX       a byte length, 0..0xffff (MOVZX from the caller's frame word)
    [EBP+8]   the address of `length` bytes to copy; RET 0x4 pops it

## The disassembly (0x45f730..0x45f79b, next function 0x45f7b0)

| Address   | Instruction                          | Reading                                                |
|-----------|--------------------------------------|--------------------------------------------------------|
| 0x45f736  | `CALL 0x464770`                      | `unit_get_server_cmd` (names.tsv): ECX the unit, its +0xd8 word is the queue record |
| 0x45f73d  | `TEST ESI,ESI; JZ 0x45f74b`          | a null record takes the growth path like the filled one |
| 0x45f741  | `MOV EAX,[ESI+4]; ADD EAX,1; CMP EAX,[ESI]` | the queued count plus one against the capacity (unit-packet-queue-drain.md: the fields are capacity +0, count +4, buffer +0xc); equal falls through to growth, unequal skips it (`JNZ 0x45f754`) |
| 0x45f74d  | `CALL 0x45f610`                      | the queue's growth (net-packets.md:975): EAX and EDI the unit, with no record it allocates a zeroed 16-byte record and stores it (FUN_004647a0), then a buffer of slot × (count + 5) with the old contents copied; its answer replaces the current record |
| 0x45f754  | `MOV EAX,[0x7a5230]`                 | DAT_007a5230, the slot size the growth cached on first use: the largest table size among ids with a unit handler, plus 5 (net-packets.md:976) |
| 0x45f75b  | `CMP EBX,EAX; JLE 0x45f77c`          | a length over the slot is fatal, up to and including equality passes |
| 0x45f762  | `PUSH 0x127f; CALL 0x408090`         | `assert_caller_address` with line 4735 pushed; its answer goes to AppError `FUN_00408a60` under the word at 0x6cc837 (the empty string), three words cleaned by `ADD ESP,0xc`, then `PUSH -1; CALL 0x681e09` — exit -1 does not return in the game |
| 0x45f782  | `IMUL EDX,EAX; ADD EDX,[ESI+0xc]`    | dest = buffer + queued count × the slot-size word (on the fatal branch, whatever the exit call left in EAX) |
| 0x45f78b  | `CALL 0x6829c0`                      | the range copy of gamedata-record-copy.md:21: destination pushed last so it is arg(0), then source ([EBP+8]) and size (EBX); it bounds-checks the pair first (0x6829d0..0x6829da) and forwards sizes of 0x100 and above elsewhere; the callee pops nothing, the caller cleans three words |
| 0x45f793  | `ADD [ESI+4],1`                      | the queued count goes up by one; then `POP ESI; POP EBP; RET 0x4` |

The record fields match the drain's view (unit-packet-queue-drain.md): capacity +0,
queued count +4, buffer +0xc — the slot at index i holds the packet image the
drain reads first-byte-first.

## The oracle

`tools/emu/unit_packet_enqueue.py` plants two queue records with buffers, a source
block and a fake unit in emu memory, scripts DAT_007a5230 per case and hooks the
six callees: the record getter (its ECX read is logged), the growth (its EDI read,
answering the second planted record), the assert trio, the exit hook and the copy —
the last with each argument logged and the bytes written by the hook itself. The
exit answer is scripted small because on the fatal branch it becomes EAX, which is
the multiplier nothing reloads after that branch rejoins the enqueue path; the
copy hook's answer is the function's final EAX. Six fixed cases cover an in-room
enqueue, a null record, a queue at capacity, a fatal length, the boundary length
and an empty copy; random padding brings the total to 60. The comparison is the
ordered event log, EAX, the post-call ESP after `RET 0x4`, EBX/EDI/ESI/EBP as sent,
the current record's count and other words, the whole buffer region and the source
block left behind. Six planted defects — a flipped capacity comparison, a dropped
growth on either path, a slot index off by one, a strict size gate and an unchanged
count — each diverge on a fixed case; caught at the default count and at
`--count 1` (run 2026-12-17: `cd tools/emu && .venv/bin/python unit_packet_enqueue.py --exe /path/to/game.exe --mutation-check`). No counterpart in d2d: the client's packet queue is not ported.