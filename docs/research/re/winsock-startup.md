# FUN_0040d890 — `winsock_startup`

Traced 2026-12-17 with tools/emu/winsock_startup.py. 57 bytes, two named callers
plus a third direct call site.

## Disassembly (0x40d890..0x40d8c8)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 0040d890 | `PUSH EBP` / `MOV EBP,ESP` / `SUB ESP,0x194` | a 0x194-byte local region under the cookie |
| 0040d899 | `MOV EAX,[0x749de0]` / `XOR EAX,EBP` / `[EBP-4],EAX` | the /GS security cookie |
| 0040d8a3 | `LEA EAX,[EBP-0x194]` / `PUSH EAX` / `PUSH 0x101` | the buffer and the version word MAKEWORD(1,1) |
| 0040d8af | `CALL 0x006b0132` | the import thunk whose table entry resolves to WSAStartup (stdcall, two stack words) |
| 0040d8b7 | `NEG EAX` / `SBB EAX,EAX` / `ADD EAX,0x1` | one when the call answered zero, else zero |
| 0040d8bb | `MOV ECX,[EBP-4]` / `XOR ECX,EBP` / `CALL 0x00681a48` | __security_check_cookie on the restored global |
| 0040d8c5 | `MOV ESP,EBP` / `POP EBP` / `RET` | the frame leaves; nobody cleans anything, there are no arguments |

## Reading

A function with no arguments of its own. It brings Winsock up: WSAStartup runs
against a frame-local buffer with version 1.1 requested, and the answer is turned
into the boolean "it worked" — one when WSAStartup returned zero (WSASucceeded),
zero for any error code including the negative ones. EAX carries that mapping out;
the WSADATA contents are left in the frame for whoever wants them, but no caller
reads them either. The three call sites each gate network work on the answer:
`host_address_string` (net-join.md resolves a hostname through gethostbyname only
once Winsock is up), `bnftp_get_patch` before a patch download, and an unnamed
region at 0x51d115. safesock.md carries the same function as "WSAStartup(1.1), the
result dropped".

## Oracle

    cd tools/emu && .venv/bin/python winsock_startup.py --exe /path/to/game.exe --mutation-check

The oracle hooks the import thunk itself (two stack words, stdcall): it records the
buffer pointer and the version word, optionally places bytes through that pointer
and returns a scripted answer. Fixed cases cover a success with a buffer write —
the wrapper must pass the frame-local slot exactly, and machine.call pins sp so the
slot keeps one fixed address — WSA error -1, other nonzero codes, and the version
word 0x101. Five planted defects — the inverted mapping, a negative error counted
as success, the raw return left in EAX, version word 0x202, and the buffer pointer
forgetting the SUB — diverge on them; ESP returns to where the call began, EBX and
ESI and EDI survive, and the local region holds only what the hook placed plus the
cookie word. 60 cases pass with the mutants caught at both the default count and
`--count 1`.