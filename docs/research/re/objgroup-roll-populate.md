# FUN_005528e0 — `objgroup_roll_populate`

One of the three readers of the objects.txt `PopulateFn` byte: function-ids.md:55 lists
`FUN_00552610` at `0x5527ee`, `FUN_00552840` and `FUN_005528e0` against the `0x731d00`
table, and objects.md "Random object groups per room (FUN_00552610)" describes the row
layout this function walks. XrefsTo on 0x5528e0 returns no call site and no data
reference (measured 2026-12-13), so the dispatch reaching it is indirect.

## The disassembly (0x5528e0..0x5529fb)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x5528e8..0x5528f3 | `MOV ESI,EDX` / `MOV EBX,ECX` / the two saved at `[EBP-0x4]`, `[EBP-0x8]` / `PUSH ESI` / `CALL FUN_0061a1f0` | the room test from EDX; objects.md step 2 calls it the "real level id" gate |
| 0x5528f8..0x5528fa | `TEST EAX,EAX` / `JZ 0x5529f6` | a 0 answer returns at once with EAX 0 |
| 0x552900..0x55290a | `MOV EAX,[EBP+0x8]` / `PUSH EAX` / `CALL FUN_006412f0` / `MOV EDI,EAX` | the stack argument (the function is `ret 0x4`) is the objgroup index; `objgroup_row` hands back the 0x34-byte row |
| 0x55290c..0x552919 | `MOV EDX,ESI` / `MOV ECX,EBX` / `CALL FUN_00546fa0` / `MOV ESI,EAX` / `JZ 0x5529f5` | the saved registers go back into ECX and EDX, then the objrgn.cpp rng (objects.md:41) yields the seed pair; a null row returns that pointer with the pair unstepped |
| 0x55291f..0x552947 | `MUL 0x6ac690c5` / `ADD ECX,[ESI+4]` / both halves stored / `MUL 0x51eb851f` / `SHR EDX,5` / `IMUL EDX,EDX,0x64` / `SUB ECX,EDX` | the pair step `low * 0x6ac690c5 + high` with both halves written back, and the roll = the new low word modulo 100 (magic divide, `shr 5`) |
| 0x552950..0x55296c | `MOV EBX,[EDI + ESI*4]` / `JZ 0x5529f5` / `MOVZX EDX,byte ptr [ESI + EDI + 0x28]` / `ADD EAX,EDX` / `CMP ECX,EAX` / `JL 0x552977` / `CMP ESI,8` | the walk over eight entries: a null id ends the run with the accumulator, otherwise the cumulative-prob byte at `+0x28+i` joins it and the first index where the roll sits below the total (signed) takes the hit path |
| 0x552977..0x552988 | `PUSH EBX` / `CALL FUN_00640e90` / `MOV [EBP+0x8],EAX` / `MOV AL,byte ptr [EAX+0x1b2]` / `CMP AL,0xa` / `JC` | `objects_row` for the id, its `PopulateFn` byte must sit below 10 |
| 0x55298a..0x5529a4 | `PUSH 0xca8` / `CALL FUN_00408090` / `PUSH EAX` / `PUSH 0x6cc837` / `CALL FUN_00408a60` / `ADD ESP,0xc` / `PUSH -1` / `CALL FUN_00681e09` | the abort trio: `assert_caller_address`, the diagnostic with the log global and the line, then the fatal exit (runtime-support.md "The internal-error path") |
| 0x5529a9..0x5529c0 | `MOVZX EAX,AL` / `MOV EAX,[EAX*4 + 0x731d00]` / `JZ 0x5529f5` / `PUSH EAX` / `CALL dword ptr [0x6cc34c]` / `JNZ` | the table slot, a null slot returning 0, then the slot pushed through the global at `DAT_0x6cc34c`; a non-zero answer jumps to the trio with line 0xcab |
| 0x5529c9..0x5529d6 | `MOV AL,byte ptr [ESI + EDI + 0x20]` / `CMP AL,0x80` / `JC` | the density byte for this entry, below 0x80 or the trio with line 0xcac |
| 0x5529d8..0x5529f3 | `MOV ECX,[EBP+0x8]` / `MOVZX ESI,byte ptr [ECX+0x1b2]` / ECX and EDX restored / `PUSH 0x64` / `PUSH EBX` / `PUSH EAX` / `MOV EAX,[ESI*4 + 0x731d00]` / `CALL EAX` | the tail call `PopulateFn[fn](density, id, 100)` with ECX and EDX as they came in; EAX is that answer |

Two hundred and eighty-three bytes, one stack argument. The density reaches the tail
call in AL, and the upper bytes of EAX are zero because the `DAT_0x6cc34c` call
answered 0 — the check at 0x5529be is what makes that push a clean word. The three
returns that skip the tail call leave EAX at 0 (room gate, null slot), at the seed
pointer (null row) or at the running probability total (null id, or the walk past the
eighth entry).

```sh
cd tools/emu
.venv/bin/python objgroup_roll_populate.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005528e0` | `objgroup_roll_populate` | ECX and EDX in registers plus the objgroup index on the stack (`ret 0x4`): the room test on EDX, `objgroup_row` for the index, one objrgn.cpp rng step whose low word modulo 100 is the roll, then the row's eight ids walked against the cumulative probability bytes at `+0x28`. On a hit `objects_row` reads the id, its `+0x1b2` byte selects a `0x731d00` slot, `DAT_0x6cc34c` vets the slot and `PopulateFn[fn]` runs with the density at `+0x20+i`, the id and 100. Returns that answer. XrefsTo: no call site, no data reference (measured 2026-12-13) | `components/game/objgroups.cpp` replays the room walk of FUN_00552610 (objects.md "d2d today"); this dispatcher has no counterpart found in the tree |

## What belongs to it

The row is the one objects.md documents: eight u32 ids at `+0x00..0x1f`, eight u8
densities at `+0x20..0x27` passed to the populate function as `param`, eight u8
cumulative weights at `+0x28..0x2f` summing to 100, then four tail bytes this function
leaves unread. `objgroup_row` (0x6412f0) hands back the row for the index and 0 past
the count, `objects_row` (0x640e90) the objects.txt row for an id, and the ten-slot
`PopulateFn` table at 0x731d00 is listed in objects.md with its nine live slots.

The seed pair comes from the rng objrgn.cpp owns (objects.md:41, and
furniture-theme-select0.md reads the same call for its parity bit), so the step here
lands on the object stream the populate functions draw from further on. The pair step
itself is the drlg LCG shape recorded in objects.md: `s = s * 0x6ac690c5 + high`.

## Oracle

`tools/emu/objgroup_roll_populate.py` hooks the room gate, `objgroup_row`, the rng step
and `objects_row`, plus the global at `DAT_0x6cc34c` and the ten table slots, which it
rewrites per case with registered stub addresses. Each case writes a fresh 0x34-byte row
block and a 0x200-byte object block, calls the function, and compares EAX, the call
sequence with the arguments each callee saw, and the seed pair read back afterwards.
The three abort calls are hooked and `FUN_00681e09` raises, because game.exe exits
there; the abort is compared by line and by the diagnostic words. Thirteen fixed shapes
cover a hit on the second entry, the closed room gate, a null row, a walk that reaches
the last entry, a null id mid walk, the wrapping seed, the `PopulateFn` byte at 10, a
null slot, a non-zero dispatch answer, a density at 0x80, a row of eight ids, the first entry
hitting and a roll past the whole row, and the random sweep varies the registers, the
row and the seed.
