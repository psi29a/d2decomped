# D2Win: Add one message handler (`FUN_00506c40`) — game.exe 1.14d

Traced 2026-12-27 with tools/emu/d2win_msg_handler_add.py. The per-entry
callee of `d2win_msg_handlers_add` (`FUN_00506da0`, d2win-msg-handlers-add.md;
net-join.md "D2Win shutdown" names the mirror removal side).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00506c40` | `d2win_msg_handler_add` | 152 bytes (0x00506c40..0x00506cd8), fastcall ECX owner, EDX kind (0..3), the code at `[EBP+8]` and the handler at `[EBP+0xc]` on the stack (`RET 8`). A null owner takes an assert block first (line constant 0x13); kinds above 3 return with EAX unchanged; otherwise a jump table at 0x506cd8 dispatches per entry through one of four tagged helpers. Verified by `tools/emu/d2win_msg_handler_add.py --mutation-check` | not ported: d2d's front end reads SDL events itself in one loop (apps/d2d/main.cpp) |

## Disassembly

| Range | Instructions | Meaning |
|---|---|---|
| 0x506c40..0x506c61 | `test ecx,ecx; jnz ...; push 0x13; call 0x408090; push eax; push 0x6cc837; call 0x408a60; add esp,0xc; push -1; call 0x681e09` | the null-owner assert block: line constant 0x13 through `d2d_assert_caller_address` (which answers the continuation address 0x506c4e), the empty string at 0x6cc837, then `0x681e09(-1)` — the same trio event-handler-register.md reads for its twin |
| 0x506c63..0x506c68 | `cmp edx,3; ja ...; jmp dword [edx*4+0x506cd8]` | kinds 0..3 dispatch through the table (DumpBytes 2026-12-27: kind 0 → 0x506c6f, 1 → 0x506ca2, 2 → 0x506cb4, 3 → 0x506cc6); above 3 the function returns with EAX unchanged |
| 0x506c6f..0x506c9f | kind 0: `cmp dword [ebp+8],0x111/0x101/0x100`, each pushing line 0x17 / 0x18 / 0x19 into the assert block; else push handler, code, owner and `call 0x420c50` | the three codes take the assert block with their own line constants (checks run in this order); any other code registers through the tag-G helper. net-join.md reads these codes as window messages on the removal side (lines 0x34..0x36 there) |
| 0x506ca2 / 0x506cb4 / 0x506cc6 | kinds 1, 2, 3: push handler, code, owner; `call 0x420bf0` / `0x420c30` / `0x420c10` | each helper (`ret 0xc`) passes the handle in EDI, the handler in ESI and a tag plus the code to `FUN_00420a70`; measured tags (event-handler-register.md): kind 0 → 0x534d5347, kind 1 → 0x534d5348, kind 2 → 0x534d534a, kind 3 → 0x534d5349 |

EAX semantics: kinds 0..3 answer the helper's result (no register adjustment
on any block); an out-of-range kind keeps the incoming EAX; both assert-block
entries end inside the no-return tail of `0x681e09`. The line constants 0x13
and 0x17..0x19 follow the source-line convention event-handler-register.md
reads (its twin uses 0x110 and 0x114); which source file they belong to was
not established.

## Verification

```sh
cd tools/emu
.venv/bin/python d2win_msg_handler_add.py --exe /path/to/game.exe --mutation-check
```

The oracle hooks the four helpers (`ret 0xc`, recording which fired plus owner,
code and handler) and `0x408a60` / `0x681e09` on the fatal path (the last one
redirects to the harness's return sentinel so the no-return tail is
observable), and diffs an ordered event log, EAX per path and the caller
registers against a model. Fixed cases cover each kind's helper, the three
kind-0 special codes with their distinct line constants, a null owner with two
kinds and an out-of-range kind; twelve planted mutants are each caught at the
default count and at `--count 1`.