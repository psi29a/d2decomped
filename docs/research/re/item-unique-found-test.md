# FUN_005564d0 — `item_unique_found_test`

drops.md's unique section describes the found state around this function: "One
found already (bit set in `game+0x1b24`) fails but for a quest item (Items
`+0x12a`); FUN_00556530 sets the bit unless nolimit ... its own found test
(`FUN_005564d0`, quality 7 and the bit) is skipped only for a quest item, and an
index past 0x1000 fails (no row comes near)." The sibling `FUN_005564a0`
(`unique_found_test`, names.tsv) answers the same bit for a game pointer and a
raw id; this one derives both from the item itself, and its only caller is
`FUN_00556530`, the found-mark function drops.md describes (call at 0x556593).

## The disassembly (0x5564d0..0x556522, ECX a game context, EDX an item, plain RET)

| Address   | Instruction                               | Reading                                              |
|-----------|--------------------------------------------|------------------------------------------------------|
| 0x5564d2  | `MOV EDI,EDX` / `PUSH EDI`                 | the item goes on the stack for both callees          |
| 0x5564d7  | `CALL 0x00627e70`                           | the item's quality word (inventory.md: quality 5 for sets) |
| 0x5564dc  | `CMP EAX,7` / `JZ`, else answer 0            | quality 7 is a unique (cube.md "quality 7")          |
| 0x5564e7  | `CALL 0x00629da0`                            | the item's UniqueItems row index (items-common-trace.md) |
| 0x5564ec  | `TEST ESI,ESI` / `JZ` -> answer 0             | a null game context answers 0 after that call        |
| 0x5564f7  | `CMP EAX,0x1000` / `JA` -> answer 1           | an index strictly past 0x1000 answers 1               |
| 0x556500  | `SAR ECX,5`; `[ESI+ECX*4+0x1b24]`             | the found-bit word for that index                     |
| 0x55650a  | `AND EAX,0x1f`; `AND ECX,[EAX*4+0x6ce268]`    | masked by the bit table (bit-ops.md: `1 << i`)       |

The caller takes a nonzero answer as "already found" and fails the mark
(`JNZ 0x5565cf` -> 0), skips the test entirely for a quest item
(`CMP byte [EBX+0x12a],0` / `JNZ` past it) and rejects indices `>= 0x1000` with
its own signed `JG` before setting the bit — so this function's answer-1 path for
past-limit indices is defensive. ESI and EDI are pushed and restored; nothing
else survives beyond the answer.

## The oracle

`tools/emu/item_unique_found_test.py` hooks `FUN_00627e70` and `FUN_00629da0`
(each one stack word, logging the item pointer), scripts the quality and index,
plants words in a fake game's bit array at +0x1b24, and checks the returned
dword, the callee call log (one call when the quality gate fails, two otherwise,
in that order), the post-call ESP after the plain RET and the incoming ESI/EDI
sentinels. Fixed cases cover the quality gate, both word-index directions, the
equality boundary at 0x1000 itself (it reads the found-bit word and does not take the strictly-past-limit branch), a huge index and a null game;
random padding runs to `--count` (default 60). Six planted defects — quality gate
ignored, index limit off by one, null game answering 1, a wrong word stride, a
constant mask instead of the bit's own and a failed test answering 1 — each
diverge on a fixed case.