# FUN_00639f70 — `state_second_base_checked`

Traced 2026-12-17 with tools/emu/state_second_base_checked.py. 51 bytes, one caller.

## Disassembly (0x639f70..0x639fa0)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 00639f70 | `PUSH EBP` / `MOV EBP,ESP` | frame |
| 00639f73 | `MOV EAX,[EBP+8]` | the unit, one stack word |
| 00639f78 | `JNZ 0x00639f99` | a valid unit skips the error path |
| 00639f7a | `PUSH 0x99` | this entry's assert line |
| 00639f7f | `CALL 0x00408090` | d2d_assert_caller_address, hands the call site back in EAX |
| 00639f84 | `PUSH EAX` | the site |
| 00639f85 | `PUSH 0x6cc837` | the empty-string diagnostic text |
| 00639f8a | `CALL 0x00408a60` | the internal-error report |
| 00639f8f | `ADD ESP,0xc` | |
| 00639f92 | `PUSH -0x1` | |
| 00639f94 | `CALL 0x00681e09` | exit(-1), does not return |
| 00639f99 | `PUSH EAX` / `CALL 0x00625be0` | the unchecked getter underneath |
| 00639f9f | `POP EBP` / `RET 4` | the getter's answer is the return value |

## Reading

One stack word (stdcall, `RET 4`): a unit. A null unit runs the line-0x99
internal error (the report gets the empty string at `DAT_006cc837` and the call
site, then exit(-1)). A valid one forwards the unit to `FUN_00625be0` and
answers with its result: without a stat block (`unit+0x5c`) or without that
block's `+0x10` flag bit `0x80000000`, 0; otherwise the first state bitmap's
pointer (stat `+0x58`) plus 4 bytes for each of ((count at `[0x744304]+0xc4` +
31, rounded by the callee's CDQ/AND trick) / 32) words — the second bitmap sits
behind the first (states.md "The two state bitmaps"). The only caller is
0x571205 inside `FUN_005711d0`, the stats packet builder, which then walks that
many dwords from the answer.

## Oracle

    cd tools/emu && .venv/bin/python state_second_base_checked.py --exe /path/to/game.exe --mutation-check

The oracle runs the real `FUN_00625be0` underneath: a synthetic data-tables
struct carries the chosen count, and a fake unit's `+0x5c` names a stat block
with the flag set or clear (or none). Fixed cases walk counts 1 and
67 on valid units, the null unit, a stat block without the flag, and count -1
(the signed rounding reads word zero like 0); each checks EAX, ESP back where
the call began and the blocks' first words unchanged. Five mutants — the pet
getter's line 0xa3c, a null unit answering 0 instead of exiting, the extra
words dropped, the flag not checked, and the word count off by one — each caught
at the default count and at --count 1 (run 2026-12-17, logs
/tmp/t497_mc_default.txt and /tmp/t497_mc1.txt).

d2d: not ported. No disagreement found.