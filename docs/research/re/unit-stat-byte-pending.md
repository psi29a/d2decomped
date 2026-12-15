# SOURCE: the pending stat-byte message — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `005718c0`. The file
string it allocates with, `0x6e1534`, reads `.\UNIT\SUnitMsg.cpp`, which is the
file the queue attributes to it. Read from the disassembly of the function; run
by `tools/emu/unit_stat_byte_pending.py` (`--mutation-check`) with the unit block
seeded, the allocation hooked and the node it hands back inspected afterwards.
Re-check with `python3 tools/ghidra/fn.py 005718c0`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005718c0` | `unit_stat_byte_pending` | fastcall ECX the unit, DX a code byte, one stack dword (`RET 4`). The low word of DX is compared against 0xff and the branch is taken on the carry, so a code of 0xff or more reaches the internal error on line 0x2ad with the empty string at 0x6cc837 and then `FUN_00681e09(-1)`. Otherwise a 0x14-byte node comes from `FUN_0040b430(".\\UNIT\\SUnitMsg.cpp", 0x2af, 0)`: `+0` = 0, `+4` = the opcode byte 0x9e, `+8` = the unit id at unit `+0xc`, `+0xc` = the code byte, `+0x10` = the stack dword. The node joins the unit's message words: `+0xec` takes it when it reads 0, an existing `+0xf0` tail links it through its own `+0`, and `+0xf0` ends at the node. The unit is pushed and `FUN_0064c040` runs; its answer is the value handed back in EAX. 16 xref sites in 3 callers (XrefsTo 2026-12-15) | not compared with d2d yet |

## The node

| Offset | Field | Source |
|---|---|---|
| +0x0 | next | zeroed, then written by an older tail when one exists |
| +0x4 | opcode | the byte 0x9e |
| +0x8 | unit id | unit `+0xc` |
| +0xc | code | the low byte of DX |
| +0x10 | value | the stack dword |

names.tsv row 0046bc70 (`countdown_unit_id_set`) reads unit `+0xc` as the unit id
and gives 0xffffffff for a null pointer; the body here guards the pointer the
same way — when the unit is null it writes 0xffffffff into node `+8` at
0x57191d..0x571922 — and the first access to the unit is the `[unit+0xec]` read
at 0x571933, which faults on a null pointer before any list store is reached. Row 0053bee0 (`scmd_set_unit_stat`) uses 0x9e for the S->C
stat byte and rejects a stat of 0xff or more, the same bound this function
applies to the code byte.

## The error path

`FUN_00408090` is names.tsv row 00408090, `assert_caller_address`: it returns
its own return address and does not read the line word the body pushes. The
string it returns goes to `FUN_00408a60` together with the empty string at
0x6cc837, and `FUN_00681e09(-1)` follows. frontier-ring.md:35 names the pair.

## The callers

XrefsTo on 2026-12-15 lists 16 call sites in three functions: `FUN_005726c0`
with 14 of them, plus `FUN_00533c70` and `FUN_0056aa50`. names.tsv row 005738d0
(`merc_events_clear`) cites the last two of its own callers.

## The frame

`PUSH EBP; MOV EBP,ESP; PUSH EBX; MOV BX,DX` and `PUSH ESI`, so only the low word
of DX takes part in the check. EBX, ESI and EBP are restored before `RET 4`,
which pops the value word.
