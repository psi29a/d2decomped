# A save's item bitstream (`FUN_0062cbe0`, `FUN_0062a970`)

`ITEMS/Items.cpp`. The item reader checks the "JM" when its fourth
argument is set (a save), reads the 32-bit flag word, then hands compact
items (flag 21) to `FUN_0062a970` and the rest to `FUN_0062cbe0`. Both take
the **save file's version** as their last argument: the player load passes
the header's (+4), the client's item packets pass `0x60`
(1.14d). Every version check below compares that number, never the
item's own 10-bit version.

Read from game.exe's code in call order; d2d's reader is
`components/d2s/d2s_items.hpp` `detail::item`, checked on 21 real 1.14d
saves (`test_d2s`, every list ends on the next "JM").

## The extended item (`FUN_0062cbe0`), in read order

| Bits | Field |
|---|---|
| 10 | item version |
| 3 | mode; 3 or 5 (ground): 16 x, 16 y; else 4 body slot, 4 x, 4 y, 3 page |
| 32 | code (`TXT_Items_ConvertItemCodeToItemClassId`) |
| 3 | filled sockets |
| 32 | the item's seed, only in a save: the unit's init seed, and its rng is seeded from it |
| 7 | item level (below 1 becomes 1) |
| 4 | quality |
| 1 (+3) | picture variant |
| 1 (+11) | class-specific auto affix (shifted by the save version: ≤ 0x58 none, 0x59 +1) |
| by quality | low / superior 3; normal: below; magic 11 + 11; set 12; unique 12; rare / crafted 8 + 8 and six 1 (+11) affixes; tempered 8 + 8 |
| 16 | runeword (flag 26), stored as the first magic prefix |
| 3 + 7 + 7-bit name | ear (flag 16): class, level, the name to a 0 |
| 7-bit name | personalized (flag 24), to a 0 |
| 1 (+32 +32 (+32)) | realm data, only in a save past version 0x56; the third word past 0x5d |
| ItemStatCost row 31 | armour: defence, Save Bits less Save Add (11, 10) |
| row 73 (+ row 72) | armour and weapons: max durability; non-zero: durability (row 72's Save Bits, 9; 8 before version 0x60) |
| 9 | stackable: quantity (8 up to version 0x50) |
| row 194 | socketed (flag 11): the socket count (4) |
| | a packet stops here for an unidentified item |
| 5 | set items past version 0x54: which bonus lists follow |
| lists | the property list, then the set lists, then the runeword's, each to 0x1ff |

Normal quality: a charm (identified, or in a save) has 1 bit, then an
11-bit prefix (set) or suffix (clear); a body part that isn't a player's
has 10 bits; a scroll or a book (ItemTypes, not the code) has 5 bits.

Properties: 9-bit stat, then Save Param Bits and Save Bits less Save Add
from ItemStatCost. Stats 17 (+18), 48 (+49), 50 (+51), 52 (+53), 54
(+55, +56) and 57 (+58, +59, and stat 326 set to 1) read their partners
too. Saves before 0x5d had their own widths for a few stats
(item_addclassskills and its neighbours, item_singleskill's 14 bits);
d2d reads them as below (`detail::width`, `detail::stat_109`).

The older column: ItemStatCost's loader list (`FUN_00637a00`) puts
"save bits" at record +0x19, "save add" +0x1c, "save param bits" +0x24,
"1.09-save bits" +0x1a and "1.09-save add" +0x20. `FUN_0062cbe0` sets an
index to 1 when the save's version is below 0x5d and reads +0x19 + index
and +0x1c + 4 x index, so such a save takes the 1.09 columns for defence
(row 31), max durability (73), durability (72, but 8 bits below 0x60),
the socket count (194) and every property. Its generic property reader
(`FUN_0062ac80`) also reads the param bits at +0x24 + 4 x index (+0x28,
which the loader list doesn't fill: 0 in every row of the loaded table,
read under the emulator, so such a save has no param bits), and below 0x5d
reads stats 0x5c / 0x5e as 0x5d, 0x5f / 0x61 as 0x60, 0x62 / 100 as 99,
0x65 / 0x67 as 0x66 and 0x68 / 0x6a as 0x69, each read with its own
record's widths. Its other cases (below 0x5a, 0x58) never run, since
`FUN_0056a090` takes versions 0x5c up. Of the versions d2d loads (92..96)
only 92 (0x5c) is below 0x5d. Of the fixed fields only defence (row 31)
has a 1.09 width of its own (10 bits less 10, not 11); rows 70, 73 and
194 are the same in both columns.

## What this changed in d2d

- The bit d2d read after the name and kept as `bit_after` is the realm
  flag. When it's set, 3 words follow (1.14d), so d2d's reader would have
  lost its place in the bits. It now reads and writes them as the compact
  path already did (`detail::realm`, `write_realm`).
- The compact path and the realm data compared the item's own version;
  they compare the save's now (`Bits::file_version`). For 1.14d saves
  both numbers pass every check.
- A tome's 5 bits belong to normal quality and come before the runeword.
  Normal tomes are never runewords or personalized, so the bits on disk
  are the same.
- Defence, max durability, durability and the socket count go by their
  rows' Save Bits and Save Add (31, 73, 72, 194; durability 8 bits before
  version 0x60, the socket count no add), read and written alike
  (`detail::field_width`). d2d had them fixed at 1.14d's numbers (11 less
  10, 8, 8 + 1, 4), and its writer wrote defence so even where the
  reader took the row's: a row 31 wider than 11 bits misread an armour
  and the bits after it in the View codec.
- Saves before 0x5d take a second set of Save Bits (ItemStatCost's
  older column) for defence, durability, sockets and properties; d2d
  reads 1.14d's only (`ponytail:` in `detail::item`).
- A normal charm's bit and affix and a monster body part's 10 bits are
  read and written (`ItemTables::charms` / `body_parts`, from ItemTypes
  rows 13, 40 and not 7 through the item's type and type2, as
  `FUN_00629bb0` tests them). A scroll or book's 5 bits go by ItemTypes
  rows 22 / 18 the same way (`ItemTables::books`; 22 tested first, then
  18, in `FUN_0062cbe0`'s quality-2 case). None of the 21 saves
  has a normal charm or a body part; `test_d2s` checks both on a
  synthetic list.

## The parameter splitter `FUN_0065cb60`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
`0x65cb60..0x65cbab` with Ghidra headless (Disasm, 2026-12-22). Four stack words and
`RET 0x10`: a packed word and three pointers (`[EBP+8]`, `[EBP+0xc]`, `[EBP+0x10]`,
`[EBP+0x14]`). `XrefsTo 0x65cb60` lists the one site `0x62df5c` in `FUN_0062cbe0`
(measured that date): the reader asks `FUN_00411020` for id 0xa, hands that answer
over with three locals, then clamps the third output to 7 and reads an index as
third + 8 x second. The same reader calls its brothers `param_split_9_5`,
`param_split_9_5_8_8` and `param_split_9_5_7` (unnamed-frontier.md).

A null among the three pointers takes one error path — the assert helper
`FUN_00408090` with line 0x1aa, the report `FUN_00408a60` with `DAT_006cc837`, then
−1 to the exit `FUN_00681e09`. No test reads the packed word itself. The
first of the three tests comes before `PUSH EBX`, `PUSH ESI` and `PUSH EDI`; the
other two after, which shows in `ESP` where a run stopped and in `EBX`/`EDI` holding
what those gates had just loaded.

Past them the low five bits go through `IMUL` with 0x55555556: the product's high
word plus its own sign bit is the quotient, which lands in the second pointer;
`(v & 0x1f) − 3 x quotient`, the remainder, goes to the third; `(v >> 5) & 0x1f`
(SAR on the signed word, then masked) to the fourth. `POP EDI`, `POP ESI` and
`POP EBX` give those three back as they came in, so at the return only `EAX`
(3 x the quotient, from `LEA EAX,[EAX+EAX*2]`), `ECX` (the remainder) and `EDX` (the
second pointer) carry anything.

```sh
cd tools/emu && .venv/bin/python param_split_class_tab.py --exe /path/to/game.exe --mutation-check
```

The oracle plants three output buffers whose words differ, hooks the assert helper,
the report and the exit — the last one ends the run where game.exe's own would not
come back — and runs a model of the body. It compares the diagnostic calls in order
with their words and the three buffers at each moment (which places each store
after each gate), then either the registers at the return with the buffers
afterwards, or the registers where the run stops. Seven fixed cases cover a zero
word, five bits set, both fields at once, a negative word and each of the three
pointers missing; random cases re-roll the word and the buffers. Twelve planted
defects are checked — `the_first_gate_reads_the_value_word`,
`the_second_gate_reads_the_fourth_word`, `the_quotient_divides_by_four`,
`the_magic_uses_the_low_word`, `the_remainder_is_the_quotient`,
`the_high_field_shifts_by_six`, `the_low_mask_is_a_byte`,
`the_word_returned_is_the_quotient`, `the_two_outputs_are_swapped`,
`the_assert_line_is_one_lower`, `the_tag_word_is_another_one` and
`the_exit_code_is_zero` — each diverging on a fixed case, which the self-check
proves, and caught at the default count and at `--count 1`.
