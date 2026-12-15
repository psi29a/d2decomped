# SOURCE: the monster's skill sound lookup — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `004f4f40`, the sound
a monster plays when it starts one of its skills. unit-sounds.md:203 already
names it as "the matching MonSounds Skill1..4 for a monster" inside Charge's
`FUN_004c9b40`, and unit-sounds.md:279 lists it under "Not ported". This row
adds the reading from the disassembly and the oracle run. Read from the
disassembly (146 bytes, 0x4f4f40..0x4f4fd1 plus the four-entry jump table at
0x4f4fd4) and its one callee; run by `tools/emu/monster_skill_sound.py`
(`--mutation-check`), which builds the MonStats block, the rows and a
monsounds row, hooks the row getter and records the index it is handed.
Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x4f4f40 0x4f4fd2`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004f4f40` | `monster_skill_sound` | Fastcall, ECX the unit and EDX the skill id, both saved before the work. A null unit answers 0. The unit's dword at `+4` is the MonStats class id (collision.md's table); a negative one answers 0, and so does one at or above the count the block the pointer at 0x744304 names keeps at `+0xa80`. The row is that block's `+0xa78` base plus the class id times 0x1a8, and a row address of 0 answers 0 too. The row's signed word at `+0x14` goes to `FUN_00656f90` (names.tsv's `monsounds_row`, datatbls.md's "A monsounds row", 0x94-byte rows), and a null answer stops the run at 0. Then the eight signed words at row `+0x170 + 2i`, the monster's Skill1..Skill8 per objects.md, are compared with the skill id in order; a match at slot 0..3 takes the dword at monsounds `+0x44 + 4*slot` through the jump table at 0x4f4fd4 (0x4f4fa8, 0x4f4fad, 0x4f4fb2, 0x4f4fb7 reading `+0x44`, `+0x48`, `+0x4c`, `+0x50`), a match at slot 4..7 is passed over, and the loop ends at slot 8. The answer is `max(EDX, 0)`: `SETL` then `SUB EAX,1` and `AND EAX,EDX`. EBX, EDI and ESI are saved and restored; the two pushes are popped. Its one call site (XrefsTo, measured 2026-12-15) is `FUN_004c9b40` at 0x4c9c1b, reached when the unit's `+0` dword is 1, with EDX the caller's own second argument | not compared with d2d yet |

## The caller

`FUN_004c9b40` (game-srcfiles.tsv places it in SKILLS/SkillsPal.cpp) reaches
this function on the Charge branch: the unit's dword at `+0` equal to 1 selects
the monster route, ECX is the unit and EDX is `[EBP-0x8]`, the caller's second
argument, the skill id. The caller then tests the answer with `JLE` and plays
it. unit-sounds.md:203 describes the same call as "the matching MonSounds
Skill1..4 for a monster", and the four-entry table here matches that wording:
slots 0..3 only.

## What the oracle pins

The rig seeds the game block (`+0xa78` base, `+0xa80` count), the pointer at
0x744304, the MonStats rows (the `+0x14` index word, the neighbour word and
the eight skill words) and a 0x94-byte monsounds row with eight dwords at
`+0x44`. The row getter is hooked with a one-word stack, so the index it is
handed is recorded as an event next to the value the run leaves in EAX, the
saved registers and the ESP the run pops back to.

Run
`cd tools/emu && .venv/bin/python monster_skill_sound.py --exe /path/to/game.exe --mutation-check`:
its `ok:` line prints the tested case count, and the mutation run prints one
`caught` line per planted model defect, ending `mutants ok`. Those defects are:
the null-unit gate dropped, the class id read at `+0`, the class gate taken as
unsigned, the class bound one too high, the row stride 0x1a4, the null-row gate
dropped, the index word read at `+0x16`, the index word left unsigned, the row
call dropped, the skill words read one word later, the first match winning
instead of the last, a match at slot 4..7 counted, the sound slot read at
`+0x48`, the clamp dropped, the answer the sound plus one, EBX, EDI and ESI
taken as clobbered and the stack words left on the stack. The fixed cases cover
a plain hit on slot 0, two slots matching, a match at slot 5, a negative sound,
a class id of -1 and of the count, an index word of 0xffff whose neighbour
differs, a zero base with a class id of 0, a null unit, a null monsounds row, a
unit whose `+0` differs from its `+4`, a skill list shifted by one word and a
hit with four distinct sounds.

Two details the cases pin through the real code: the class bound is a signed
`JGE` against the count while the class id itself is only rejected when
negative, and the clamp is `SETL`/`SUB`/`AND` rather than a compare-and-move,
so a negative sound leaves 0 and a positive one leaves the sound unchanged.