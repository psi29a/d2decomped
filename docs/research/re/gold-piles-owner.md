# SOURCE: the gold piles owner — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `0057f390`, the
writer that gives dropped gold piles an owner id (items.md:363). Read from
the disassembly (127 bytes, 0x57f390..0x57f40e, `RET 0xc`) and from the
helpers it calls; run by `tools/emu/gold_piles_owner.py` (`--mutation-check`),
which hooks the gold drop, the type check, the owner store and the three
error helpers, and reads the call list and the registers back after the run.
Re-check with `"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x57f390 0x57f410`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0057f390` | `gold_piles_owner` | ECX passes through unread, EDX the owner unit; stack: the unit the gold drops from (+8), the amount (+0xc) and a word the body does not read (+0x10). While the amount is over zero (signed), `FUN_0055a090` drops up to 0x20 gold piles at the drop unit's spot and hands them back through an array and a count; at zero or below (signed) the call is skipped and the amount comes back in EAX. For each pile `FUN_0062b400` (names.tsv `item_unit_type`) has to answer 4, else the internal error raises on line 0x24c with the empty string at 0x6cc837 and the exit follows. Each checked pile then takes `FUN_00629ed0` (names.tsv `item_data_set_c`) with (pile, value), the value read from the owner unit's `+0xc` by `FUN_00451f50` (the unit id, or -1 for a null unit). One call site (XrefsTo, measured 2026-12-17): `FUN_0057f700` at 0x57fac2, the PlrModes corpse walk, which reads the dead unit's stat 0xe, zeroes it right after, and passes it as the amount (the caller's transfer call is tagged `.\PLAYER\PlrModes.cpp` at line 0x349) | not compared with d2d yet |

## The callees

`FUN_0055a090` drops gold piles of the code "gld " — d2d-ported at
travel.cpp:325, documented at combat.md:784 and items.md:366. It takes the
drop unit in EDX, the amount, the output array, the output count and the
maximum 0x20; it does not use ECX.

`FUN_0062b400` is `item_unit_type`: 0 for a unit that is not a type-4 item
unit, the class from the item's record for an item unit. `FUN_00629ed0` is
`item_data_set_c`: it stores a word at item data +0xc (items-common-trace.md;
a null unit, a wrong type or null data is fatal). items.md:360 reads that
word as the item's owner id, and items.md:363 names this function as the
writer outside the inventory moves.

`FUN_00451f50` is the null-safe read of `+0xc` (items.md:126 keeps the struct
unidentified); the sibling oracle unit_stat_byte_pending.py cites names.tsv
row 0046bc70 for reading a unit's `+0xc` as the unit id.

## The error path

A type answer other than 4 pushes the line 0x24c, takes the caller's address
through `FUN_00408090` (`MOV EAX,[ESP]; RET`), reports the internal error
through `FUN_00408a60` with the empty string at 0x6cc837 (runtime-support.md
"The internal-error path") and exits through `FUN_00681e09(-1)`.

## What the oracle pins

Twenty-five planted model defects, each caught: the owner word read at +0x8,
the null owner answering 0, the owner store dropped, the store's arguments
swapped, the pile order reversed, the count one short, the type call dropped,
the class check dropped, the class check asking 3, the store placed before
the check, the fatal line 0x24d, the exit code 0, the assert text at another
file string, the caller-address string altered, the drop handed the owner
unit, the drop amount plus one, the drop maximum 0x1f, the drop skipped for
a positive amount, the drop run for a zero amount, the signed check made
unsigned, EAX left at 0, and EBX, ESI, EDI or EBP taken as clobbered. Fixed
cases cover a single pile with an owner id, three piles, a drop answering
none, a null owner unit, a zero amount, a signed-negative amount, a fatal on
the second pile, a fatal on the first pile and one unit of gold; 31 more are
random.