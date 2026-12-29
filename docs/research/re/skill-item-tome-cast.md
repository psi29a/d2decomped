# SOURCE: the carried item a scroll or a tome casts with — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited` on 2026-12-28
(`python3 tools/gaps.py`): `005bf3e9` (290 bytes) — source column SKILLS,
`SKILLS/SkillItem.cpp` line 1121, cited at skills-frontier.md:43. That row
reads the branch out of `FUN_005bf3d0` (srvdofunc 113, the scroll and tome
cast that objects.md:535 and itemmode.md:165 describe) as "not independently
callable", which is why this entry gets its own oracle instead of joining
`tools/emu/skills_frontier.py`. The queue item that brought it here is BK859.
Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x5bf3e9 0x5bf508 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005bf3e9` | `skill_item_tome_cast` | The body of `FUN_005bf3d0` from its jump at `0x5bf3e9`: it inherits that frame, so `[ebp+8]` is the skill id and `[ebp+0xc]` a second word the body does not read, and it cleans 8 (`RET 8`). `FUN_0063b2c0` on the inventory record in EAX gives the first node; a null one answers 0 at `0x5bf493`. Per node `FUN_0063dfd0` gives the carried item, `FUN_00629bb0(item, 0x12)` tests a book and, on a zero answer, `FUN_00629bb0(item, 0x16)` a staff or a rod; `FUN_00627f80(item, 0)` gives the stat slot and `FUN_006374b0(slot)` the row, a book comparing `[row+0xc]` against the skill id and a staff `[row+8]`. A match reads `FUN_00625480(item, 0x46, 0)`, and only a book reaches that test — the staff path jumps to `0x5bf43c` past it — so a book whose count is not above 0 is skipped. `FUN_0063e020(node)`, the signed byte at the item data's +0x69, picks the sender: id 1 takes the hand branch (`FUN_0045ae20` then `FUN_0045adf0`, y before x, into `FUN_0055e170` with the item's id, x, y and a pointer to the skill id), id 2 the belt branch (x before y, into `FUN_00562390` with one extra leading zero word), any other id ends the walk with 0. Both senders' answers are dropped and the function returns 1. `tools/emu/skill_item_tome_cast.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md).

## The disassembly (0x5bf3e9..0x5bf508)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 005bf3e9..f6 | `PUSH EBX` / `PUSH ESI` / `PUSH EDI` / `PUSH EAX` / `CALL 0x63b2c0` / `MOV EDI,EAX` / `TEST EDI,EDI` / `JZ 0x5bf493` | the four pushes leave room for the caller's own locals below; the inventory record in EAX goes to the first-node walker, whose answer is the node in EDI; a null node takes the exhaustion tail |
| 005bf3fc | `MOV EBX,dword ptr [EBP + 0x8]` | the skill id, read once and kept in EBX for the whole walk |
| 005bf400..12 | `PUSH EDI` / `CALL 0x63dfd0` / `MOV ESI,EAX` / `PUSH 0x12` / `PUSH ESI` / `CALL 0x629bb0` / `TEST EAX,EAX` / `JZ 0x5bf45d` | per node: the carried item in ESI, then the book test; a zero answer falls into the staff test at `0x5bf45d` |
| 005bf414..2c | `PUSH 0x0` / `PUSH ESI` / `CALL 0x627f80` / `MOVZX EAX,AX` / `PUSH EAX` / `CALL 0x6374b0` / `TEST EAX,EAX` / `JZ 0x5bf483` / `CMP dword ptr [EAX + 0xc],EBX` / `JNZ 0x5bf483` | the book's stat slot, its row and the row's `+0xc` word against the skill id; a null row or a miss joins the walk's next node |
| 005bf42e..3a | `PUSH 0x0` / `PUSH 0x46` / `PUSH ESI` / `CALL 0x625480` / `TEST EAX,EAX` / `JLE 0x5bf483` | the charge count for stat 0x46, and the test that skips a book with none left. Only a book reaches it: the staff path at `0x5bf481` jumps to `0x5bf43c` |
| 005bf43c..56 | `TEST EDI,EDI` / `JZ 0x5bf493` / `PUSH EDI` / `CALL 0x63e020` / `SUB EAX,0x1` / `JZ 0x5bf4d1` / `SUB EAX,0x1` / `JNZ 0x5bf493` / `TEST ESI,ESI` / `JNZ 0x5bf49e` | the owner id: 1 takes the hand branch, 2 the belt branch, any other id ends the walk with 0. The `TEST ESI,ESI` holds on both matching paths, the item being non-null there |
| 005bf45d..81 | the same shape with `PUSH 0x16` and `CMP dword ptr [EAX + 0x8],EBX` / `JZ 0x5bf43c` | the staff or rod test: its row field is `+0x8`, and a match jumps straight past the charge read |
| 005bf483..8d | `PUSH EDI` / `CALL 0x63dfa0` / `MOV EDI,EAX` / `TEST EDI,EDI` / `JNZ 0x5bf400` | the next node; a null one leaves EDI at 0 and falls into the exhaustion tail |
| 005bf493..9b | `POP EDI` / `POP ESI` / `XOR EAX,EAX` / `POP EBX` / `MOV ESP,EBP` / `POP EBP` / `RET 0x8` | the exhaustion tail: 0 in EAX and the frame the caller set up |
| 005bf49e..c3 | `MOV EDI,dword ptr [ESI + 0xc]` / `PUSH 0x0` / `LEA EDX,[EBP + 0x8]` / `PUSH EDX` / `MOV ECX,ESI` / `CALL 0x45ae20` / `PUSH EAX` / `MOV ECX,ESI` / `CALL 0x45adf0` / `MOV EDX,[EBP - 0x4]` / `MOV ECX,[EBP - 0x8]` / `PUSH EAX` / `PUSH EDI` / `CALL 0x562390` | the belt branch: the item's id from its +0xc, then the two coordinate accessors in the order x then y, then `FUN_00562390` with one extra leading zero word |
| 005bf4d1..08 | the same two accessors in the order y then x, then `CALL 0x55e170` | the hand branch; both senders' answers are dropped and 1 comes back |

The body writes nothing outside its frame: it reads the inventory record and
the item data through the walkers alone.

## Reading

The two row fields are the ones skills.md:3348 names for this family — stat
0x46 is the carried quantity a book or a scroll lists, and a book whose count
reads 0 is the one d2d treats as none left. The owner id at the item data's
+0x69 is the hand/belt split itemmode.md:165 describes for the same cast:
"stored -> `FUN_0055e170`, belt -> `FUN_00562390`, worn -> nothing". The
walk's order is the inventory's own list order, so the first item that feeds
the skill is the one used, and the function stops at it.

The asymmetry worth keeping is the charge test's reach: a staff or a rod
matches on its row field alone and jumps past `FUN_00625480`, so a count does
not refuse a staff. A book's count does. The oracle pins both halves.

## Oracle

    cd tools/emu && .venv/bin/python skill_item_tome_cast.py --exe /path/to/game.exe --mutation-check

The oracle builds a real inventory over game.exe's own item records, so
`FUN_0063b2c0`, `FUN_0063dfd0`, `FUN_0063e020` and `FUN_0063dfa0` run for real
against the ItemTypes tables the oracle installs. It scripts the Items record
lookup, the stat-slot reader (`FUN_00627f80`), the type test (`FUN_00629bb0`),
the row lookup (`FUN_006374b0`), the charge read, the two coordinate accessors
and the two packet senders, and checks which calls happen, in what order, with
which arguments, and the returned value. The fixed cases run whatever `--count`
asks for, so `--count 1` walks them too. They cover a book behind a book whose
count is negative, an empty inventory, a staff behind a book that misses its
skill, no type match, a book with no charges, a book with a negative count, a
book on the ground, a staff in hand, a belt book behind a dead one, two books
where the second feeds, a staff behind a book, a staff in the belt, a row that
matches any skill and a staff whose other field also matches; random cases
re-roll the list length, the types, the owners, the slots, the counts and the
coordinates.

Eleven planted defects — `empty_list_walks`, `next_item_dropped`,
`row_field_swapped`, `row_match_ignores_skill`, `charges_test_dropped`,
`charges_test_signed`, `owner_test_dropped`, `owner_test_inverted`,
`hand_takes_belt_order`, `belt_takes_hand_order` and `answer_zero` — each
diverge on a fixed case, so each is caught at the default count and at
`--count 1`.
