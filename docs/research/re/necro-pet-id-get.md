# FUN_00554070 — `necro_pet_id_get`

Traced 2026-12-17 with tools/emu/necro_pet_id_get.py. 42 bytes, one caller.

## Disassembly (0x554070..0x554099)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 00554070 | `TEST ECX,ECX` | the unit in ECX |
| 00554072 | `JNZ 0x00554093` | a valid unit skips the error path |
| 00554074 | `PUSH 0xa3c` | this entry's assert line |
| 00554079 | `CALL 0x00408090` | d2d_assert_caller_address, hands the call site back in EAX |
| 0055407e | `PUSH EAX` | the site |
| 0055407f | `PUSH 0x6cc837` | the empty-string diagnostic text |
| 00554084 | `CALL 0x00408a60` | the internal-error report |
| 00554089 | `ADD ESP,0xc` | |
| 0055408c | `PUSH -0x1` | |
| 0055408e | `CALL 0x00681e09` | exit(-1), does not return |
| 00554093 | `MOV EAX,dword ptr [ECX + 0x14]` | the monster-data pointer |
| 00554096 | `MOV EAX,dword ptr [EAX + 0x40]` | the pet id inside it |
| 00554099 | `RET` | |

## Reading

ECX the unit. A null unit runs the line-0xa3c internal error (the report gets
the empty string at `DAT_006cc837` and the call site, then exit(-1)). A valid
one answers with the dword at `[unit+0x14]+0x40`, the necromancer-pet id
collision.md batch 29 documents for this accessor pair; it reads no other word
and writes nothing. The setter is `FUN_00554040` (necro_pet_id_set,
tools/emu/necro_pet_id_set.py); the only caller is `FUN_0056d840`
(necro_pet_clear), which looks the id up before clearing it.

## Oracle

    cd tools/emu && .venv/bin/python necro_pet_id_get.py --exe /path/to/game.exe --mutation-check

The oracle builds a fake unit whose +0x14 names one data block and whose +0x18
names a second carrying a different word, so a wrong pointer shows; hooks
record the diagnostic's text, site and line and stop at the exit. The getter
path checks EAX, the observed words at data+0x40, data+0x44 and alt+0x40 left
as they were, incoming ESI surviving and ESP back where the call began. Five mutants — the setter's line 0xa32 on the fatal
path, +0x44 read instead of +0x40, the block returned instead of its word, the
pointer from +0x18, and exit code 0 — each caught at the default count and at
--count 1 (run 2026-12-17, logs /tmp/t494_mc_default.txt and /tmp/t494_mc1.txt).

d2d: not ported. No disagreement found.