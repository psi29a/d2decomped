# FUN_0055b620 — `joiner_relations_broadcast`

Traced 2026-12-17 with tools/emu/joiner_relations_broadcast.py. 47 bytes, one caller.

## Disassembly (0x55b620..0x55b64e)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 0055b620 | `TEST EDX,EDX` | the new player in EDX |
| 0055b622 | `JNZ 0x0055b643` | a valid player skips the error path |
| 0055b624 | `PUSH 0x14f` | this entry's assert line |
| 0055b629 | `CALL 0x00408090` | d2d_assert_caller_address, hands the call site back in EAX |
| 0055b62e | `PUSH EAX` | the site |
| 0055b62f | `PUSH 0x6cc837` | the empty-string diagnostic text |
| 0055b634 | `CALL 0x00408a60` | the internal-error report |
| 0055b639 | `ADD ESP,0xc` | |
| 0055b63c | `PUSH -0x1` | |
| 0055b63e | `CALL 0x00681e09` | exit(-1), does not return |
| 0055b643 | `PUSH EDX` | the new player, as the iterator's stack word |
| 0055b644 | `MOV EDX,0x55b540` | the descriptor: player_relations_join_sync |
| 0055b649 | `CALL 0x005538d0` | the player-hash iterator (game in ECX), ret 4 |
| 0055b64e | `RET` | |

## Reading

ECX the game (forwarded untested), EDX the new player. A null unit runs the
line-0x14f internal error (the report gets the empty string at
`DAT_006cc837` and the call site, then exit(-1)). Otherwise the entry pushes
the unit and calls `FUN_005538d0(game, 0x55b540, unit)` — the iterator over
the player hash with the join-sync descriptor from collision.md batch 29
("Adding a joiner to each player's list"), so the new player is added to
each existing player's relation list. The iterator's return value is left in
EAX; the wrapper is a plain `RET`. The sole caller is 0x52d5e1, the join
flush's state-4 step (net-join.md), which also runs the state change
and the joined-event message around this call.

## Oracle

    cd tools/emu && .venv/bin/python joiner_relations_broadcast.py --exe /path/to/game.exe --mutation-check

The oracle hooks the iterator (records its ECX, EDX and stack word, answers
with a per-case sentinel), the diagnostic and the exit. The valid path checks
the three forwarded words exactly, EAX as the iterator's answer, incoming ESI
surviving, ESP back where the call began and both blocks untouched; the fatal
path checks the line, the text, the site and the exit code with no iterator
call. Five mutants — the pet getter's line 0xa3c, the sibling descriptor
0x55b650, the unit word as -1, ECX zeroed on the forward, and the answer
swallowed to 0 — each caught at the default count and at --count 1 (run
2026-12-17, logs /tmp/t495_mc_default.txt and /tmp/t495_mc1.txt).

d2d: not ported. No disagreement found.