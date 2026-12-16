# FUN_006414b0 — `shrine_row_at`

Row n of the shrines.txt table, with the two bounds checks the shrines code puts
in front of the table. One stack argument (`ret 4`), an index. `DAT_0096d468`
holds the row base that `d2d_shrines_txt_load` (`FUN_00641320`) writes at
0x641498 and `d2d_shrines_free` (`FUN_00641510`) clears, and `DAT_0096d46c`
holds the row count that `shrines_count` (`FUN_00641500`) returns
(unnamed-frontier.md). The body answers `base + index * 0xb8` once the index is
below the count and not negative, so a row is 184 bytes.

## The disassembly (0x6414b0..0x6414f7)

| Address  | Instruction                       | Role                                                     |
|----------|-----------------------------------|----------------------------------------------------------|
| 0x6414b3 | `MOV EAX,[EBP+0x8]`               | the stack argument, the index                             |
| 0x6414b6 | `CMP EAX,[0x96d46c]` / `JL`       | below the count: on to the sign test                      |
| 0x6414be | `PUSH 0x15f` / `CALL FUN_00408090`| too large: `assert_caller_address` with the line 0x15f     |
| 0x6414c8 | `PUSH EAX` / `PUSH 0x6cc837` / `CALL FUN_00408a60` | the report with the text at DAT_006cc837 and that address |
| 0x6414d6 | `PUSH -0x1` / `CALL FUN_00681e09` | the exit, which does not return                           |
| 0x6414dd | `TEST EAX,EAX` / `JGE`            | negative takes the same path with the line 0x160          |
| 0x6414e1 | `PUSH 0x160` / `JMP 0x6414c3`     | jumps back into the report with its own line constant      |
| 0x6414e8 | `IMUL EAX,EAX,0xb8` / `ADD EAX,[0x96d468]` | the row pointer                                 |
| 0x6414f5 | `RET 0x4`                         | the argument goes with the return                         |

The runtime helpers are the internal-error path runtime-support.md describes;
the pushed 0x15f and 0x160 are the source lines in that sense, the value
reported at run time being a code address. `XrefsTo 0x6414b0` lists nine call
sites in seven functions, measured 2026-12-14: `d2d_gamedata_object_seed`
(`FUN_00546c60`, twice), `FUN_0054f9d0` (twice), `FUN_00542b40`,
`FUN_004bd6b0`, `FUN_0054f0d0`, `FUN_0054f770` and `FUN_00552b50`. The preset
shrine maker `FUN_0054f0d0` computes its index at 0x54f153 (2 in place of a 4),
pushes it, and hands the row pointer with the unit to `FUN_00621bb0` — the pair
`tools/emu/preset_shrines.py` hooks.

## The oracle

`tools/emu/shrine_row_at.py` hooks `FUN_00408090` (recording the pushed line and
answering with the caller's return address 0x6414c8), `FUN_00408a60` (inert) and
`FUN_00681e09` (raising with its value), scripts a filled block as the row base
and a count, then checks the event list, the returned pointer or the exit value,
the row block byte for byte, the stack the `ret 4` leaves, the preserved
EBX/ESI/EDI/EBP/ECX/EDX and the stop at `RET_MAGIC`. Run it as `cd tools/emu &&
.venv/bin/python shrine_row_at.py --exe <game.exe> --mutation-check` (run
2026-12-15): `ok: 32 cases for FUN_006414b0 shrine_row_at` with 12 `caught` lines
and `mutants ok`, and the same 12 at `--count 1` (`ok: 11 cases`). The mutants `large_index_allowed`
and `negative_index_allowed` drop one of the two checks, `no_bounds_check` drops
both, `large_line_wrong` and `negative_line_wrong` swap the line constants,
`report_text_wrong`, `caller_return_ignored` and `exit_value_wrong` bend the
error path, `returns_the_index`, `element_size_wrong` and
`base_read_from_the_count` bend the pointer, and `stack_argument_not_cleaned`
drops the four bytes the `ret 4` takes off.

Fixed cases cover rows 0, 3 and 4 of a five-row table, the index at the count,
one past it, `-1`, `-0x80000000`, an empty table, a single-row table, an index
of `0x7FFFFFFE` under a count of `0x7FFFFFFF`, and a mid-range index in a wide
table.