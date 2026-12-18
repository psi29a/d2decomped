# FUN_00551c00 — `objgroup_scatter_populate`

PopulateFn 5 of the ten-slot table at `0x731d00` that objects.md:609 tabulates, the slot
`objgroup_roll_populate` tail-calls with `(param, id, 100)`. XrefsTo on `0x551c00` returns
one data reference, the pointer at `0x731d14` inside that table, and no call site
(measured 2026-12-14), so the dispatch reaching it is the indirect one through the slot.

## The disassembly (0x551c00..0x551feb)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x551c06..0x551c17 | `MOV EAX,[EBP+0xc]` / `MOV ESI,EDX` / `MOV EDI,ECX` / `PUSH EAX` / `CALL FUN_00640e90` | the second stack word (the objects.txt row index) pushed to `objects_row`; ECX and EDX saved at `[EBP-0x20]` and `[EBP-0x4]` |
| 0x551c1c..0x551c3e | `CMP byte ptr [EBP+0x8],0x80` / `JBE` / `PUSH 0x9d7` / `CALL FUN_00408090` / `CALL FUN_00408a60` / `CALL FUN_00681e09` | the first stack word is a param byte; above 0x80 takes the internal-error path with line 0x9d7 |
| 0x551c43..0x551c62 | `MOV EDX,ESI` / `MOV ECX,EDI` / `CALL FUN_00546fa0` / `MUL 0x6ac690c5` / `ADD ECX,[EDI+4]` / `ADC EDX,ESI` / the high half stored | the object seed block from the objrgn rng, then one inline step of its LCG with the carry dropped |
| 0x551c65..0x551c86 | `MUL 0x51eb851f` / `SHR EDX,5` / `IMUL EDX,EDX,0x64` / `SUB ECX,EDX` / `MOVZX EDX,word ptr [EBP+0x10]` / `CMP ECX,EDX` / `JBE` / `RET 0xc` with EAX 0 | the roll is the new low word modulo 100 (magic divide) and the third stack word is a probability; a roll above it answers 0 |
| 0x551c89..0x551c96 | `MOV ECX,[EBP-0x4]` / `LEA EAX,[EBP-0x64]` / `PUSH EAX` / `PUSH ECX` / `CALL FUN_00619730` | the room from EDX and a local rect on the stack (`ret 8`): the room pushed last, so the rect pointer is the second stack word |
| 0x551ca1..0x551cbf | `MOVZX EDX,byte ptr [EBP+0x8]` / `IMUL EAX,ECX` / `SAR EAX,7` / `IMUL EAX,EDX` / `SAR EAX,8` / `CMP EAX,ESI` / `LEA EDX,[EAX+EAX*1]` / the three counters stored / `JLE 0x551fd6` | the rect's width and height at `[EBP-0x5c]` and `[EBP-0x58]` give `tries = (((height * width) >> 7) * param) >> 8`, the round count `2 * tries` and the step budget `4 * tries`; a count at or below 0 answers 0 |
| 0x551cd0..0x551cd7 | `MOV ECX,[EBP-0x5c]` / `CMP dword ptr [EBP-0x10],0` / `JLE 0x551fd6` | the round top: the round count reached at or below 0 returns the result held at `[EBP-0x18]` |
| 0x551ce0..0x551d3d | `CMP EAX,0x2e` / `MOV EAX,[0x731d90]` / `TEST EAX,EAX` / `JG` / the inline LCG step / `DIV dword ptr [0x731d90]` or `AND EDX,EAX` / `MOV EDX,[EDX*4 + 0x731d64]` | `JE 0x551d40` at 0x551ce6 skips the lookup for a row index of 46 (0x2e), leaving the literal id 46; any other id draws an index into the table at `0x731d64` from the count dword at `0x731d90` (a mask when the count is a power of two, index 0 when it is at or below 0) and the entry replaces the id |
| 0x551d40..0x551dde | the same inline step twice, once over `[EBP-0x5c]` (width) and once over `[EBP-0x58]` (height), each added to `[EBP-0x64]` and `[EBP-0x60]` | the spot is the rect plus a draw under the width and a draw under the height; a width or height at or below 0 contributes 0 |
| 0x551de1..0x551e0e | `MOV EAX,[EBX+0xd0]` / `MOV EDX,[EBX+0xd4]` / the pushes / `LEA ESI,[EBP-0x34]` / `LEA EAX,[EBP-0x64]` / `CALL FUN_005502f0` / `CMP EAX,1` / `JNZ 0x551fc8` | the fits check on the room with the rect and the spot, the record's words at +0xd0 and +0xd4 as its two sizes; an answer other than 1 lowers only the round count |
| 0x551e14..0x551e2e | `CMP dword ptr [EBP+0x8],0x2e` / `MOV EDX,[0x731d90]` / `CALL FUN_0045c3e0` / `MOV EDX,[EAX*4 + 0x731d64]` | after the fits check, when the current id is not 46, `seed_rand_below(count)` draws a second index into the same table and replaces the id |
| 0x551e31..0x551e5b | `MOV EAX,[EBP-0x4]` / `TEST EAX,EAX` / `JZ 0x551fe2` / the seven pushes / `MOV ECX,2` / `CALL FUN_00555230` / `MOV dword ptr [EBP-0x18],0` | a null room takes line 0xa06; else the maker runs at the spot with type 2, x, y, the incoming ECX, the room, 1, 0 and 0, and its answer is dropped |
| 0x551e65..0x551ebe | `MOV EAX,[EBP-0x8]` / `SAR EAX,1` / `TEST EAX,EAX` / `JLE 0x551ec4` / the inline step / `DIV dword ptr [EBP+0x10]` / `TEST EDX,EDX` / `JNZ 0x551fc0` | the chain roll `rand(chain >> 1)`: a bound at or below 0 skips it, a non-zero answer takes the round tail |
| 0x551ec4..0x551ee7 | `TEST ESI,ESI` / `JZ 0x551fc0` / `MOV EAX,[EBP-0xc]` / `CMP EAX,4` / `MOV dword ptr [EBP-0x1c],4` / `JL` / `MOV [EBP-0x1c],EAX` | a walk only happens while a spot is still unfound, with a step limit of the budget or 4, whichever is larger |
| 0x551efc..0x551f6f | the inline step / `MOVZX EDX,byte ptr [EBX+0x162]` / `AND EAX,7` / `IMUL EDX,[EAX*4 + 0x731b7c]` / `MOVZX EDX,byte ptr [EBX+0x163]` / `IMUL EDX,[EAX*4 + 0x731b9c]` / `CALL FUN_005502f0` / `ADD dword ptr [EBP+0x10],1` / `JZ 0x551ef0` | one walk step: a fresh draw picks a direction, the record's two bytes at +0x162 and +0x163 scale the x and y direction tables, the fits check decides whether the step stops there |
| 0x551f77..0x551fb5 | `TEST ESI,ESI` / `JZ 0x551e65` / the seven pushes / `CALL FUN_00555230` / `MOV dword ptr [EBP-0x18],EAX` / `JZ 0x551fb7` / `ADD ECX,1` / `CMP ECX,8` / `JGE 0x551fd9` | a found spot makes again at type 2 and the answer becomes the result; eight successful walk makes return it (the initial make does not count), a zero answer keeps the chain going |
| 0x551fc0..0x551fd0 | `SUB dword ptr [EBP-0x14],1` / `SUB dword ptr [EBP-0xc],4` / `SUB dword ptr [EBP-0x10],1` / `CMP dword ptr [EBP-0x14],0` / `JG 0x551cd0` | the round tail: the tries count down by one, the budget by four, the round count by one, and a positive tries count starts the next round |

Three hundred and seventy-nine bytes, three stack words. The result sits at `[EBP-0x18]`
and starts at 0, so a call where each round fails answers 0, and so does one the
probability gate or a non-positive tries count stops. The counter block is
`[EBP-0x14]` tries, `[EBP-0x10]` rounds, `[EBP-0xc]` budget, `[EBP-0x8]` chain,
`[EBP-0x24]` made, and the param slot at `[EBP+0x8]` is reused to carry the current
object id from 0x551ce3 on.

```sh
cd tools/emu
.venv/bin/python objgroup_scatter_populate.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00551c00` | `objgroup_scatter_populate` | ECX and EDX in registers plus three stack words (`ret 0xc`): a param byte (above 0x80 takes error 0x9d7), the objects.txt row index and a probability word. `objects_row` gives the record, one object-seed step modulo 100 has to sit at or under the probability, `FUN_00619730` fills the room's rect and `(((height * width) >> 7) * param) >> 8` sets the tries. Each round first draws the id from the table at 0x731d64 when the row index is not 46 (row index 46 keeps the literal 46), then takes a spot inside the rect and asks the fits check with the record's +0xd0/+0xd4 sizes; after a successful fit, a current id other than 46 draws again through `seed_rand_below`. It makes an object at the spot and then walks up to `max(budget, 4)` steps of the record's +0x162/+0x163 bytes against the direction tables at 0x731b7c/0x731b9c until a check takes a spot; the initial make does not count toward the cap, and eight successful walk makes end the call. Reached only through the PopulateFn slot at 0x731d14 (objects.md:609 lists it as slot 5) | `components/game/objgroups.cpp` ports the fits check, the density count and the probability gate this function is called through; the scatter walk itself has no counterpart found in the tree |

## What belongs to it

The record is an objects.txt row: `objects_row` (0x640e90) hands it back for the row index
and the words at +0xd0 and +0xd4 are the object's footprint, the bytes at +0x162 and
+0x163 its walk step on each axis. `FUN_00619730` is the room rect filler the object
spawners share, `FUN_005502f0` the fit check objgroups.cpp:282 ports, and
`FUN_00555230` the unit maker units.md:387 documents for its fastcall shape (type 2 here
for an object). `FUN_00546fa0` is the objrgn.cpp seed accessor objects.md:41 records and
`FUN_0045c3e0` is the `seed_rand_below` the inline draws in this function copy.

The two static blocks are the ones this populate family shares: the id table at
`0x731d64` with its count dword at `0x731d90`, and the eight-entry direction pairs at
`0x731b7c` (x: -1, 0, 1, -1, 1, -1, 0, 1) and `0x731b9c` (y: -1, -1, -1, 0, 0, 1, 1, 1).
Row index 46 is the object id the table stands in for; any other row index draws
inline before the spot, and after a successful fit a current id other than 46
draws again through `seed_rand_below`, which is the ordering the oracle compares.

## Oracle

`tools/emu/objgroup_scatter_populate.py` hooks the six callees (`objects_row`, the seed
accessor, the rect filler, the fits check, the maker and `seed_rand_below`) and records
what reached each one. Each case writes the record block, the seed pair, the id table,
its count and the two direction tables into the machine, calls the function, and compares
EAX, the callee log with the arguments each callee saw, and the seed pair read back
afterwards. The random sweep varies the param byte, the row index (with 46 weighted
alongside other ids so both the literal and table paths run), the probability word, the seed pair, the rect corners and sizes,
the table entries and count, the direction tables, the record's size and step bytes and
the answers the fits check and the maker hand back; the maker answers cycle so both the
zero and the non-zero legs of the chain run. The `--mutation-check` sweep reports
each planted model bug as caught, among them the reversed probability compare, the dropped spot base, the walk and budget counts,
the table index and count shapes, the swapped walk axes and step bytes, the direction
mask, the eight-made cap and the two round-tail decrements (run 2026-12-18:
`cd tools/emu && .venv/bin/python objgroup_scatter_populate.py --exe /path/to/game.exe --mutation-check`).
