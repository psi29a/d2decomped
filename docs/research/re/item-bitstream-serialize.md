# FUN_006313e0 — `item_bitstream_serialize`

Runs the item bitstream serializer over a block and answers how much of it the
serializer used. Six stack arguments (`ret 0x18`); collision.md:5067 reads the
call as `FUN_006313e0(item, buf, 0x400, 1, 1, 0)`, the byte count landing at the
inactive record's `+0xc`, and frontier-ring.md:311 has `plrsave_item_read`
(`FUN_005316d0`) call it with a unit, a buffer and a length the same way.

The block is the 20-byte struct names.tsv describes for `bitreader_init`
(`FUN_00410e40`): +0 the buffer, +4 the bit length (bytes × 8), +8 a byte count,
+0xc a partly-used flag and +0x10 a flag the callee sets. The answer comes from
`bitreader_bytes_used` (`FUN_00410e90`): +8, plus 1 when +0xc is set — unless
+0x10 is set, and then the call answers 0.

## The disassembly (0x6313e0..0x63142a)

| Address  | Instruction                                | Role                                                    |
|----------|--------------------------------------------|---------------------------------------------------------|
| 0x6313e3 | `MOV EAX,[EBP+0x10]` / `MOV ECX,[EBP+0xc]` | the byte count and the buffer, arguments 3 and 2         |
| 0x6313e9 | `SUB ESP,0x14`                             | the 20-byte block in the frame                           |
| 0x6313ec | `PUSH EAX` / `PUSH ECX` / `PUSH EDX`       | `bitreader_init(&block, buffer, bytes)`, arguments pushed last first |
| 0x6313f7 | `MOV EAX,[EBP+0x1c]` … `MOV ECX,[EBP+0x8]` | argument 6, 5, then argument 1 into ECX                   |
| 0x631409 | `CALL FUN_006312b0`                        | the serializer: ECX the unit, EDX the block, arguments 4 to 6 on the stack |
| 0x63140e | `CMP dword ptr [EBP-0x4],0x0` / `JZ`       | the block's +0x10 flag: set, the answer is 0              |
| 0x631414 | `XOR EAX,EAX`                              | 0                                                        |
| 0x63141c | `LEA EAX,[EBP-0x14]` / `PUSH EAX` / `CALL FUN_00410e90` | otherwise the bytes used                        |
| 0x631428 | `RET 0x18`                                 | the six arguments go with the return                      |

`XrefsTo 0x6313e0` lists ten call sites in six functions, measured 2026-12-14:
`d2d_plrsave_item_read` (`FUN_005316d0`), `FUN_005317b0` (five),
`FUN_00541b10` (the inactive record of collision.md), `FUN_0053cef0`,
`FUN_0053eae0` and `FUN_0055a2a0`.

## The oracle

`tools/emu/item_bitstream_serialize.py` lets the two small helpers run for real
and hooks the serializer `FUN_006312b0` as a recorder that also scripts what it
leaves in the block, so both branches of the flag run. It checks the recorded
call — ECX, the three stack arguments, the block pointer, and the block's buffer
and bit length as `bitreader_init` left them — the answer, the stack the
`ret 0x18` leaves and the preserved EBX/ESI/EDI/EBP. Run it as `cd tools/emu &&
.venv/bin/python item_bitstream_serialize.py --exe <game.exe> --mutation-check`:
`ok: 32 cases for FUN_006313e0 item_bitstream_serialize` with 13 `caught` lines
and `mutants ok`, and the same 13 at `--count 1` (`ok: 7 cases`) (run 2026-12-15). The mutants
`this_slot_wrong`, `first_argument_is_the_reader`, `stack_arguments_shifted`,
`third_stack_argument_dropped` and `edx_not_the_reader` bend what reaches the
serializer; `init_bytes_and_buffer_swapped` and `init_bits_not_scaled` bend the
block the model expects; `flag_from_the_wrong_field`, `error_flag_ignored`,
`error_flag_test_inverted` and `error_returns_one` bend the flag leg;
`partial_byte_not_counted` drops the extra byte; and
`stack_argument_not_cleaned` drops the six words the `ret 0x18` takes off.

Fixed cases cover a clean run, a run that leaves a partly used byte, a flagged
run, a run that used no bytes with and without the partial flag, a flagged run
with the flag set and a whole word used, and a call whose arguments differ from
collision.md's shape.