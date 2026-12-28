# FUN_0040df20 — `socket_getname_locked`

Traced 2026-12-17 with tools/emu/socket_getname_locked.py. 58 bytes, one caller.

## Disassembly (0x40df20..0x40df57)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 0040df20 | `PUSH EBP` / `MOV EBP,ESP` / `PUSH EBX` / `PUSH ESI` / `PUSH EDI` | frame and saved registers |
| 0040df26 | `MOV ESI,ECX` / `LEA EDI,[ESI+0xc]` | ECX = the connection record; its +0xc is a critical section |
| 0040df2b | `PUSH EDI` / `CALL [0x6cc218]` | EnterCriticalSection(&record+0xc) through the KERNEL32 slot |
| 0040df34 | `MOV EAX,[EBP+8]` / `MOV ECX,[ESI+8]` | the caller's stack word and the SOCKET at record+8 |
| 0040df3a..3d | `PUSH EAX` / `PUSH EBX` / `PUSH ECX` / `CALL 0x6b0144` | getsockname (WS2_32, stdcall over three stack words): socket from record+8, the EDX input as the name pointer, the stack word as the socklen pointer |
| 0040df42 | `PUSH EDI` / `CALL [0x6cc214]` | LeaveCriticalSection(&record+0xc) |
| 0040df4b..52 | `XOR EAX,EAX` / `POP EDI` / `CMP ESI,-1` / `SETNZ AL` | one unless getsockname answered SOCKET_ERROR |
| 0040df53..57 | `POP ESI` / `POP EBX` / `POP EBP` / `RET 0x4` | the saved registers come back and the stack word is cleaned by the return |

## Reading

A sibling of `socket_send_locked` (src-frontier.md) in the Battle.net connection
helpers: fastcall with one stack word, RET 0x4. ECX = the connection record whose
+8 holds the SOCKET and whose +0xc guards it; EDX = a name out-buffer; the stack
word = the socklen pointer. The section is taken, `getsockname` runs on the three
pointers, the section is released, and the answer is the boolean "it did not fail
with SOCKET_ERROR". The record itself stays untouched — the callers see the address
only through getsockname's own writes into EDX. The one caller `FUN_0051c9e0`
(`bnet_dword_gated_call_243` in names.tsv) fetches a connection from a static
handle first and propagates the wrapper's answer unchanged; safesock.md lists the
neighbouring fields of the same record.

## Oracle

    cd tools/emu && .venv/bin/python socket_getname_locked.py --exe /path/to/game.exe --mutation-check

The oracle hooks the getsockname thunk (three stack words, recording the socket,
the name pointer and the socklen word, returning a scripted answer) and replaces
the Enter/LeaveCriticalSection stub slots so their order lands in an event log that
must read enter → getsockname → leave. Fixed cases cover success, SOCKET_ERROR,
another nonzero code and a zero socklen word; six planted defects — the mapping
inverted for errors, any nonzero answer counted as failure, the events out of
order, the socklen word dropped, the name pointer dropped and the socket read from
record+4 instead of record+8 — diverge on them. ESP returns to where the call began
after RET 0x4, the connection block and the name buffer stay as they were, EBX, ESI
and EDI survive and EAX carries the mapped answer. 60 cases pass with the mutants
caught at both the default count and `--count 1`.