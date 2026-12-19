# FUN_00540000 — `free_party_control`

Traced 2026-12-18 with tools/emu/free_party_control.py. 171 bytes,
`0x540000..0x5400aa`, a plain `RET` with no stack words: the host's game block
arrives in ECX. party.md:20 documents it as FreePartyControl — "frees the
member nodes, the party subs, then the control block itself (game teardown;
`.\UNIT\Party.cpp` lines 0x3f/0x43/0x47)" — and net-host.md places the single
`D2UnitPartyControl` at game +0x1d2c. Its one caller is the game free
`FUN_0052c7f0` (XrefsTo, 2026-12-18), whose teardown also runs the neighbouring
`game_arena_free` at +0x1d28 (names.tsv).

## Disassembly (0x540000..0x5400aa)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 00540000..07 | `PUSH EBP` / `MOV EBP,ESP` / `SUB ESP,0x8` / `PUSH EDI` / `MOV EDI,ECX` | frame; the game block goes to EDI, kept in scratch `[EBP-8]`/`[EBP-4]` later |
| 00540009..24 | `TEST` / `JNZ 00540029` / `PUSH 0x2e` / `CALL 0x408090` / `PUSH EAX` / `PUSH 0x6cc837` / `CALL 0x408a60` / `ADD ESP,0xc` / `PUSH -1` / `CALL 0x681e09` | a null game block asserts id 0x2e through the call-site helper and the diagnostic (DAT_006cc837 is the empty file name, as in bnet_figure_token.py), then hands -1 to the fatal exit |
| 00540029..34 | `MOV EDX,[EDI+0x1d2c]` / `TEST` / `MOV [EBP-8],EDX` / `JZ 005400a6` | the control pointer; a null one skips everything, the stored copy down to the final clear |
| 00540037..3c | `MOV EBX,[EDX+4]` / `TEST` / `JZ 0054008a` | the first party sub starts at control +4; an empty sub list jumps straight to the control free |
| 00540040..4b | `MOV EDX,[EBX+4]` / `MOV ESI,[EBX+8]` / `MOV [EBP-4],ESI` / `JZ 0054006d` | the sub's member-chain head at +4 and its next sub at +8; the next-sub word is held in scratch before anything frees |
| 0054004d..68 | `MOV ECX,[EDI+0x1c]` / `MOV ESI,[EDX+4]` / `PUSH 0` / `PUSH 0x3f` / `PUSH 0x6e0b88` / `CALL 0x40b480` / `TEST ESI,ESI` / `MOV EDX,ESI` / `JNZ 00540050` | the member loop: each block goes through the free wrapper (pool in ECX from game+0x1c, the block in EDX, ".\UNIT\Party.cpp", line 0x3f, 0), the chain running through member +4 with the next link read before its block is freed |
| 0054006a..84 | `MOV ESI,[EBP-4]` / `MOV ECX,[EDI+0x1c]` / `PUSH 0` / `PUSH 0x43` / `PUSH 0x6e0b88` / `MOV EDX,EBX` / `CALL 0x40b480` / `TEST ESI,ESI` / `MOV EBX,ESI` / `JNZ 00540040` | the sub itself at line 0x43, then the walk continues at the saved +8 word |
| 00540086..9b | `MOV EDX,[EBP-8]` / `POP ESI` / `MOV ECX,[EDI+0x1c]` / `PUSH 0` / `PUSH 0x47` / `PUSH 0x6e0b88` / `CALL 0x40b480` / `MOV dword ptr [EDI+0x1d2c],0x0` | after the last sub: the control block at line 0x47, then the slot takes 0 |
| 005400a5..aa | `POP EBX` / `POP EDI` / `MOV ESP,EBP` / `POP EBP` / `RET` | the frame unwinds; EAX is whatever the last call left and the caller ignores it |

## Reading

The shapes match party.md's description: the control block keeps its counter
at +0 and the sub list at +4 (walked through each sub's +8 word, newest first);
a sub keeps its member chain at +4; a member is `nUnitGUID` plus the `pNext`
link at +4. The three line numbers are the Party.cpp source lines 0x3f / 0x43 /
0x47 that party.md cites, and each free goes through the same wrapper with the
pool from game+0x1c — the stand-in used by the other teardown oracles.

Two edges matter for a port: a null control pointer is skipped silently (the
slot is already 0), while a null game block does not reach any of it — it takes
the assert-and-exit path instead. The wrapper's return value is unused, so the
stand-in can answer anything.

## Oracle

The wrapper and the fatal exit are hooked stand-ins that record their arguments;
the diagnostic pair stands in too (the real FUN_00408a60 reaches an import),
which lets the null-block case run to its RET with page 0 mapped so the
post-exit reads stay observable. The model replays both walks over a word
store — machine words in a real run, a seeded dict in the fixed-case self-check
— and compares the recorded calls against it plus each word of the game block,
its final +0x1d2c included. Four fixed cases cover a sub with two members
followed by an empty one, a real control whose sub list is empty, the null game
block and a null control slot; random cases re-roll sub and member counts. Seven
planted defects — `frees_sub_before_members`, `members_walk_via_plus_zero`,
`outer_next_via_plus_four`, `line_ids_shifted`, `skips_control_free`,
`slot_not_cleared` and `pool_from_control` — are caught at the default count and
at `--count 1` (2026-12-18).

```
cd tools/emu && .venv/bin/python free_party_control.py --exe /path/to/game.exe --mutation-check
```