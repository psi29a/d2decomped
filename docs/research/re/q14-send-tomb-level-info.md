# FUN_0059d6a0 — `q14_send_tomb_level_info`

Traced 2026-12-17 with tools/emu/q14_send_tomb_level_info.py. 126 bytes, one caller (quests-act2.md:527 already describes it as `Q14_SendTombLevelInfo`).

## Disassembly (0x59d6a0..0x59d71d)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 0059d6a0..d2 | canary, `PUSH EBX/ESI/EDI` | frame; ECX the game goes to ESI, EDX the object to EDI |
| 0059d6b5..bc | `MOV EDX,0xd` / `CALL 0x543640` | quest record lookup (ECX the game): record 13, the Seven Tombs' (spawning.hpp:139) |
| 0059d6c1..cd | `PUSH 0x45f` / `MOV EDX,0x6e2068` / `CALL 0x5531c0` | the client stream of the object (ret 4; the pushed word is its SCmd.cpp line, objects.cpp:491); its answer goes to EDI and the record to EBX |
| 0059d6cf..d3 | `MOV byte [EBP-0x14],0x50` / `MOV word [EBP-0x13],0xd` | the packet head on the frame: S->C 0x50, type word 0xd |
| 0059d6e0..ec | `MOV EAX,[ESI+0xc0]` / `PUSH EAX` / `CALL 0x61aeb0` | the tomb level id: [game+0xc0] -> dungeon +0x48 -> act +0x94 (drlg.md:1677 "Act 2's layout") |
| 0059d6f0 | `MOV word [EBP-0x11],AX` | a zero id leaves the payload word 0 |
| 0059d6f6..f9 | `LEA ECX,[EAX-0x42]` / `MOV word [EBP-0x11],CX` | otherwise the payload is the id minus 0x42, kFirstTalRashasTomb (level_ids.hpp:80), truncated to a word |
| 0059d6fd..700 | `MOV EDX,[EBX+0x18]` / `MOV [EDX+0x34],EAX` | the id is cached at record data +0x34 — SevenTombsQuest's true_tomb (act2/seven_tombs.hpp) |
| 0059d703..08 | `LEA EDX,[EBP-0x14]` / `CALL 0x53d7e0` | scmd_copy_15 queues the fifteen bytes of the frame (ECX the stream, plain RET) |
| 0059d70d..1d | canary check, `POP EBX/ESI/EDI`, `RET` | EAX is whatever scmd_copy_15 leaves; no stack arguments |

## Reading

Q14's tomb marker send (a2q6.cpp): the true Tal Rasha's Tomb level id goes to
the client as an S->C 0x50 packet of type 0xd carrying id − 0x42, so the client
can mark the right one of the 7 tombs, and the same id is cached into the quest
record's data (+0x34, quests-act2.md:527 "The tomb map marker"). A null dungeon
pointer or a zero answer sends type 0xd with a zero payload word and caches
nothing. The only caller is the scroll-read dispatcher FUN_00544840 at
0x5448a2, reached when the read item's code is 'trs '; 'bkd' goes to FUN_00593cb0
instead (quests-act1.md:348). d2d has no port of this sender; it ports the true_tomb
slot (components/rules/quests/act2/seven_tombs.hpp) and computes it at the act join
(components/game/world/quests/act2.cpp:51), and commands.cpp keeps the 'bkd'
branch only.

## Oracle

    cd tools/emu && .venv/bin/python q14_send_tomb_level_info.py --exe /path/to/game.exe --mutation-check

The record lookup and the client getter are hooks answering planted values; the
client call's pushed line word (0x45f) and its EDX table (0x6e2068) are logged.
FUN_0061aeb0 over [game+0xc0] runs for real through FUN_00642230, so the id comes
from a planted dungeon/act pointer chain. scmd_copy_15 is hooked: it logs its
fifteen input bytes — head {0x50, 0xd}, the payload word and a rig fill under
the frame — and answers a sentinel that must come back as EAX. The model also
checks ESP at the plain RET, EBX/ESI/EDI restored to the sent values, and the
cached word at data +0x34 (a zero id must leave it at its dirty value). Fixed
cases cover a normal id, the payload's own edge 0x42, an id past the word, both
zero-id routes, an absent record (its data read through a mapped null page) and
a null stream; random cases re-roll those choices. Nine planted defects —
`rec_index_wrong`, `line_word_wrong`, `table_wrong`, `subtype_zeroed`,
`payload_uses_raw_id`, `fill_zeros`, `dest_not_forwarded`, `cache_dropped` and
`zero_path_writes_cache` — diverge on the fixed cases, so each is caught at the
default count and at `--count 1`.