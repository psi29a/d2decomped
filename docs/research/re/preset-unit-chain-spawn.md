# FUN_00466820 — `preset_unit_chain_spawn`

Walks the room's preset-unit chain and spawns the records flagged for the
client. collision.md:3585 read it as the room's client-only preset spawner and
critters.md:9 places it in `FUN_0044c750`, the per-room bring-up that runs after
the ambient critter pass. The room arrives in ECX, the body answers nothing and
a plain `RET` takes no arguments with it.

`XrefsTo 0x466820` lists one call site, measured 2026-12-14: `FUN_0044c750` at
0x44c776, an unconditional call in the room bring-up.

## The disassembly (0x466820..0x46686e)

| Address  | Instruction                                | Role                                                       |
|----------|--------------------------------------------|------------------------------------------------------------|
| 0x466828 | `MOV EDI,ECX`                              | the room, kept in EDI                                       |
| 0x46682a | `PUSH EDI` / `CALL FUN_00619fd0`           | the first preset record, one stack word                    |
| 0x466832 | `TEST ESI,ESI` / `JZ 0x466869`             | a null head skips the loop and the epilogue                |
| 0x466836 | `TEST byte ptr [ESI+0x1c],0x1` / `JZ`      | the record's flag word: bit 0 gates the spawn              |
| 0x46683c | `LEA EAX,[EBP-0x20]` / `PUSH EAX` / `PUSH EDI` / `CALL FUN_00619730` | the room origin into the frame's block  |
| 0x466846 | `MOV ECX,[ESI]` … `MOV EDX,[ESI+0x8]`      | the five record words, the two bases shifted               |
| 0x46684e | `ADD EAX,[EBP-0x1c]` / `ADD EDX,[EBP-0x20]` | the y start and the x start out of the block              |
| 0x46685d | `CALL FUN_00466730`                        | `critter_make`: ECX, EDX and three stack words             |
| 0x466862 | `MOV ESI,[ESI+0xc]` / `JNZ 0x466836`       | the next record, back to the flag test                     |

The two helpers were read at their heads: `FUN_00619fd0` asserts a room at its
`[EBP+0x8]` argument with source line 0x2bb, then hands the room's +0x10 member
to `FUN_0066bfa0` in ECX and answers that result, `RET 0x4`. `FUN_00619730`
takes the room first and the destination block second (`RET 0x8`); with a null
room it zeroes eight words at the block, otherwise it copies the eight words at
room+0x4c into it. So the x start is room+0x4c and the y start is room+0x50.

The spawn therefore reads, per flagged record: ECX = record +0x4, EDX = record
+0x8 + xstart, the stack holding record +0x18 + ystart, then record +0x14, then
record +0. collision.md leaves the meaning of +0x1c bit 0 open; this trace
confirms the gate and the field mapping, and adds that the room origin is
fetched once per flagged record inside the loop.

## The oracle

`tools/emu/preset_unit_chain_spawn.py` builds the chain in the emulated heap and
hooks the three callees: `FUN_00619fd0` as the head supplier, `FUN_00619730` as
the writer of the two origin words the block holds, and `critter_make` as a
recorder of ECX, EDX and the three stack words. It checks the recorded calls in
order, the answer (what the last hooked call left in EAX), the stack the plain
`RET` leaves and the preserved EBX/ESI/EDI/EBP. Run it as `cd tools/emu &&
.venv/bin/python preset_unit_chain_spawn.py --exe <game.exe> --mutation-check`:
`ok: 32 cases for FUN_00466820 preset_unit_chain_spawn` with 16 `caught` lines
and `mutants ok`, and the same 16 at `--count 1` (`ok: 8 cases`). The mutants
`flag_bit_ignored`, `flag_bit_test_inverted` and `flag_bit_high` bend the gate;
`chain_walk_stops_early`, `chain_next_offset_wrong` and `null_head_spawns` bend
the walk; `spawn_order_reversed` bends its order; `origin_called_once`,
`origin_arguments_swapped` and `origin_slots_swapped` bend the origin fetch;
`x_start_not_applied`, `x_start_from_second_word` and `y_start_not_applied` bend
the two shifts; and `ecx_field_wrong`, `second_stack_word_from_flag_field` and
`stack_words_rotated` bend the words handed to `critter_make`.

Fixed cases cover one flagged record, a chain with the bit clear, a room with no
records, a mixed chain, an unflagged head followed by a flagged record, a record
whose bit 8 is set with bit 0 clear, a record whose five fields are 0xffffffff,
and a flagged record of zeroes.