# FUN_00451c70 — `event_handler_register`

Traced 2026-12-17 with tools/emu/event_handler_register.py. 136 bytes
(`0x451c70..0x451cf8`, the jump table at 0x451cf8 ends it), fastcall: ECX a
window handle, EDX a kind (0..3), param_3 a code and param_4 the handler on the
stack; each case block ends `POP EBP` / `RET 8`. The build/gaps data for this
address lists one caller — the per-entry loop of `FUN_00451db0` at 0x451df1,
which passes its ECX handle, EDX a kind read from a 12-byte registration entry
and the entry's other two words (net-join.md and handler-tables-install.md
describe that loop; the sibling `FUN_00451e10` undoes it).

## Disassembly (0x451c70..0x451cf5)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 00451c70..75 | `PUSH EBP` / `MOV EBP,ESP` / `TEST ECX,ECX` / `JNZ 0x451c96` | a null handle falls into assert block A before any kind dispatch; non-null jumps to the switch |
| 00451c77..91 | `PUSH 0x110` / `CALL 0x408090` / `PUSH EAX` / `PUSH 0x6cc837` / `CALL 0x408a60` / `ADD ESP,0xc` / `PUSH -1` / `CALL 0x681e09` | block A: line constant 0x110 through `d2d_assert_caller_address` (which returns its own continuation address, 0x451c81, into EAX), the empty string at 0x6cc837 and `0x408a60` (whose inner format is "Unrecoverable internal error %08x" at 0x6cd298), then `0x681e09(-1)` -> `0x681d27`, which the decompiler annotates no-return; execution does not reach the switch |
| 00451c96..9b | `CMP EDX,3` / `JA default` / `JMP dword [EDX*4+0x451cf8]` | kinds 0..3 dispatch through a table (measured 2026-12-17: kind 0 -> 0x451ca2, 1 -> 0x451cc2, 2 -> 0x451cd4, 3 -> 0x451ce6); above 3 the function returns with EAX unchanged |
| 00451ca2..cb3 | kind 0: `CMP dword [EBP+8],0x111`; equal -> `PUSH 0x114` / `JMP 0x451c7c` (block A with its own line); else three pushes and `CALL 0x420c50` | the code 0x111 diverts kind 0 into block A with line constant 0x114; net-join.md reads 0x111 as WM_COMMAND in the dispatch side |
| 00451cc2 / 00451cd4 / 00451ce6 | kinds 1, 2, 3: push param_4, param_3, the handle; `CALL 0x420bf0` / `0x420c30` / `0x420c10` | each helper (`RET 0xc`) saves ESI/EDI and calls `FUN_00420a70` with the handle in EDI, param_4 in ESI, and two stack words: a tag plus param_3. Measured tags: kind 0 -> 0x534d5347, kind 1 -> 0x534d5348, kind 2 -> 0x534d534a, kind 3 -> 0x534d5349 |
| 00451cf4..f5 | `POP EBP` / `RET 8` | the out-of-range exit; EAX is whatever came in |

## Reading

The four tags match the classification net-join.md measures for the dispatch
side `FUN_00420b00`: kind 0 any message, kind 1 a command id (the low word of
wParam for WM_COMMAND), kind 2 key up, kind 3 key down — so this is the
registration side that puts a handler on those buckets, per entry, from
`FUN_00451db0`. The helpers' shared body `FUN_00420a70` was not traced past its
first moves: with param_4 null it reports line 0x57 through `FUN_0041c340` and
returns 0; otherwise it looks a node up under the handle (`0x4209e0`, creating
one through `0x4208e0`) before forwarding. The line constants 0x110/0x114 follow
the source-line convention handler-tables-install.md reads at 0x153 for the same
block in `FUN_00451db0`; which source file they belong to was not established.

EAX semantics measured per path: kinds 0..3 return the helper's answer (the
call blocks make no register adjustment), an out-of-range kind keeps the
incoming EAX, and both assert-block entries end inside the no-return tail.

## Oracle

    cd tools/emu && .venv/bin/python event_handler_register.py --exe /path/to/game.exe --mutation-check

The four helpers are hooks (`ret 0xc`) recording which one fired plus the handle,
code and handler words, and answering a random value the case blocks pass through
as EAX. `0x408a60` is hooked with its three words left in place (the caller's
`ADD ESP,0xc` consumes them, matching the real callee) and records them;
`0x681e09` records -1 and redirects execution to the harness return sentinel, so
the no-return tail is observable instead of hanging. The model computes the
dispatch or the assert block — line constant, marker address (0x451c81, what
`d2d_assert_caller_address` returns for both entries), event order and EAX per
path — from the planted inputs before the call runs. Fixed cases cover each kind's
helper, both assert-block entries with their distinct line constants, a null
handle with kind 3 (the block runs before the switch) and an out-of-range kind;
random ones re-roll those choices. Twelve planted defects —
`null_block_after_switch`, `null_line_is_114`, `cmd_line_is_110`,
`marker_zeroed`, `marker_line_swapped`, `helper_table_rotated`,
`kind0_check_dropped`, `handle_not_passed`, `code_handler_swapped`,
`eax_from_incoming`, `exit_code_zero` and `tag_g_one_for_kind_zero` —
diverge on a fixed case, so each is caught at the default count and at
`--count 1`. The harness also checks EBX/ESI/EDI return as planted sentinels and
ESP ends balanced on the returning paths.