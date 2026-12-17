# FUN_00650be0 — `path_move_to_subtile`

A move wrapper around the path record. Five stack dwords and `RET 0x14`: arg1 a
dynamic path record (the record of [path.md](path.md), which lives at unit +0x2c
and on a missile's own path), arg2 a unit pointer the body reads nothing of,
arg3 a room, arg4 and arg5 the two subtile words. `XrefsTo 0x650be0` lists eight
call sites in six functions (measured 2026-12-14): `FUN_0053acc0` twice (the act
change of act1-end.md), `FUN_00554ea0` (the teleport), `FUN_005a99e0`
(`missile_ride_owner`), `FUN_004654c0` (the client hard teleport),
`FUN_00462f60` and `FUN_00574cc0` twice. missiles.md:704 already described this
row from the caller side; the oracle below pins the packing and the count write.

## The disassembly (0x650be0..0x650c20)

| Address  | Instruction                              | Role                                                     |
|----------|------------------------------------------|----------------------------------------------------------|
| 0x650be3 | `MOV AX,[EBP+0x14]` / `MOV [EBP+0x14],AX` | arg4's low word read back into its own slot (a no-op)    |
| 0x650bf6 | `MOV [EBP+0x16],CX`                      | arg5's word over the high half of arg4's slot            |
| 0x650bfa | `MOV EDX,[EBP+0x14]`                     | the pair as one dword: x in the low word, y in the high   |
| 0x650bfe | `PUSH EDX` / `PUSH EAX`                  | the room (arg3) and that dword, room on top               |
| 0x650c01 | `CALL FUN_00650910`                      | EAX arg1, the two dwords on the stack                     |
| 0x650c08 | `TEST EAX,EAX` / `JNZ`                   | a zero answer returns there with the record untouched      |
| 0x650c0f | `MOV dword [ESI+0x28],0`                 | the path point count of the record goes to 0              |
| 0x650c16 | `MOV EAX,1`                              | the answer is the constant 1, not the callee's stack value |

No instruction reads `[EBP+0xc]`, and arg2 is not passed on: the wrapper
neither reads nor forwards the unit argument to `FUN_00650910`, which receives
only the record, the room and the packed coordinates. The callee
`FUN_00650910` reads the pair back the same way — its `[EBP+0xc]` low word is x,
its `[EBP+0xe]` high word is y, its `[EBP+8]` the room — and works on the
record's own fields (+0x1c room, +2/+6 subtile, +0x30 owner, +0x34 flags,
+0x44/+0x48 size and width, +0x4c/+0x50 collision), which is the record table
of path.md. The count at +0x28 is that page's path point count, above it at
+0x24 the path point index.

## The oracle

`tools/emu/path_move_to_subtile.py` hooks `FUN_00650910` as a recorder (nstack 2,
its call tuple the record, the room and the packed dword) answering from a
per-case value, scripts a 0x30-byte record with the index and count written and a
0x10-byte unit block beside it, and checks the tuple, the return dword, both
blocks byte for byte, `ESP` after the `RET 0x14`, the restored EBX/ESI/EDI/EBP
and the stop at `RET_MAGIC`. Run it as
`cd tools/emu && .venv/bin/python path_move_to_subtile.py --exe <game.exe> --mutation-check`:
`ok: 32 cases for FUN_00650be0 path_move_to_subtile` with 12 `caught` lines and
`mutants ok`, and the same 12 at `--count 1` (`ok: 7 cases`); `| grep -c
'^caught'` prints the 12, and the runs are of 2026-12-16. The mutants
`gate_inverted`, `gate_never` and `gate_always` bend the answer test,
`points_not_cleared` and `points_offset_wrong` the count write,
`returns_the_move_answer` the constant, `packed_halves_swapped`,
`packed_high_kept`, `packed_low_unmasked` and `packed_y_dropped` the 16-bit cut
of the pair, and `room_from_the_unit_slot` and `move_stack_args_swapped` the
arguments handed to the callee.

Fixed cases cover a landing move, an answer wider than 1, the zero answer, wide
subtiles on both sides of the gate and both subtiles at 0xffff. The move itself
stays hooked: what this page claims is the wrapper's wiring and the count write.