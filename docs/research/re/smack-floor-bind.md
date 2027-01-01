# FUN_006bb870 — `smack_floor_bind`

video-drivers.md lists this as the Smack floor pool's bind, the floor twin of
Glide's: "Bind: as Glide's (fatal 0x1ef, 0x1fc / 0x1fd; floor 0x191, 0x19c /
0x19d, 0 without blocks), but the pixels go through a staging object: lock
(vtable `+100`, flags 0x21; fatal 0x20b / 0x1ad without flag bit 3 back),
decode, unlock (`+0x80`), copy to the slot's texture (`+0x14`, or
`FUN_006b38a0` when `DAT_0096f3a8` has 0x400), then the device's `+0x98(0,
texture)`". The same page records the object pair behind it: `FUN_006bb5e0`
makes `0x989bf8` / `0x989bfc` at the floor size and `0x989c00` / `0x989c04` at
32×32 with `FUN_006b3730`, and "the binds lock the first of a pair and copy from
the second".

## The disassembly (0x6bb870..0x6bba00, fastcall, plain RET)

ECX carries the driver. The body is a frame of 0x7c bytes with ESI and EDI
saved; EDI is zeroed at the top and set to 1 at the bottom, so the answer is
either 0 or 1.

| Address   | Instruction                                        | Reading                                              |
|-----------|----------------------------------------------------|------------------------------------------------------|
| 0x6bb880  | `CALL FUN_005fdea0` with (driver, 1, 0)            | a slot out of the driver's pool; `ret 0xc`           |
| 0x6bb887  | `JZ 0x6bb9eb`                                      | a 0 answer returns 0 with nothing else run           |
| 0x6bb88d  | `MOVZX EAX,[ESI+0x42]` / `TEST AX,AX`              | the owner word, read unsigned then tested signed     |
| 0x6bb896  | `PUSH 0x191`                                       | bit 15 set: the assert trio at line 0x191            |
| 0x6bb8c0  | `CALL FUN_006bb520`                                | the pool header at 0x96fc9c answers index + 1        |
| 0x6bb8c5  | `MOV [ESI+0x42],AX`                                | the owner word takes that answer                     |
| 0x6bb8d3  | `PUSH 0x19c`                                       | `index - 1` signed negative: fatal                   |
| 0x6bb8e2  | `PUSH 0x19d`                                       | `index - 1 >= [0x96fc9c]`: fatal                     |
| 0x6bb8f7  | `LEA EDI,[ECX+EAX*8-0x18]`                         | the node: `[0x96fcb4] + index * 24 - 0x18`           |
| 0x6bb8fe  | `MOV [EDI+4],ESI`                                  | the driver goes into the node's +4 word              |
| 0x6bb908  | `CALL FUN_00681ef0`                                | the frame block: word 0 is 0x7c, then 0x78 bytes cleared |
| 0x6bb925  | `CALL EAX` on `[object]+0x64`                      | lock (object, 0, the block, 0x21, 0); `ret 0x14`     |
| 0x6bb932  | `CALL FUN_006b20e0`                                | a nonzero lock answer logs 0x6fc2a4 and the code     |
| 0x6bb937  | `TEST byte ptr [EBP-0x78],0x8`                     | the block's byte at +4 must carry bit 3              |
| 0x6bb93d  | `PUSH 0x1ad`                                       | without it, fatal                                    |
| 0x6bb952  | `CALL FUN_006bb720`                                | decode ((block+0x10) >> 1, driver, block+0x24); `ret 0xc` |
| 0x6bb967  | `CALL EDX` on `[object]+0x80`                      | unlock (object, 0); `ret 8`                          |
| 0x6bb974  | `CALL FUN_006b20e0`                                | a nonzero unlock answer logs 0x6fc284 and the code   |
| 0x6bb97e  | `TEST [0x96f3a8],EAX`                              | the mask at 0x6ce290 picks the present path          |
| 0x6bb996  | `CALL FUN_006b38a0`                                | present through the helper: (node+8, [0x9702b8], object); `ret 4` |
| 0x6bb9b0  | `CALL EDX` on `[[node+0xc]]+0x14`                  | present through the object: (that object, [0x989bfc]); `ret 8` |
| 0x6bb9cb  | `CALL FUN_006bb2d0`                                | the reuse path marks the owner word used             |
| 0x6bb9e4  | `CALL EAX` on `[object]+0x98`                      | the device is told (object, 0, node+0xc); `ret 0xc`  |
| 0x6bb9e6  | `MOV EDI,1`                                        | the answer is 1 whatever that call returned          |

The assert trio is the same three calls the Glide rows describe: `FUN_00408090`
hands back the line it was given, `FUN_00408a60` takes the format string at
0x6cc837 and the line, then `FUN_00681e09` exits with −1.

The reuse path at 0x6bb9b7 skips the frame block, the lock and the decode: it
runs `FUN_006bb2d0`(the pool header, the owner word) and takes the node's +0xc
word as the answer. Both paths meet at the `+0x98` call and at the answer 1.

The path selector is a `TEST`, so it asks whether the two words share a bit;
the docs phrase the same test as "`DAT_0096f3a8` has 0x400". The identical shape
appears at 006b612e in `FUN_006b5d40` and 006b7446 in `FUN_006b72a0`, which the
same page documents that way.

## The oracle

`tools/emu/smack_floor_bind.py` plants a driver, a pool header, a node array and
four objects — the lock / unlock object, the `+0x98` object, the staging object
and one per node — then runs the function with the slot helper, the two pool
helpers, the decoder, the present helper, the error logger and the assert trio
hooked. It compares the answer, whether the assert trio ended the run, the owner
word, the pool's two words, the node's +4 / +8 / +0xc words and the ordered
callee log against a model transcribed from the table above. The lock slot fills
the frame block the bit 3 test and the decoder read from, which is what makes
those two branches reachable from an oracle. Fixed cases cover a fresh owner
word, a reused one, the two fatal index checks — an index of −1 and one past the
pool's size — a lock failure, an unlock failure, a missing bit 3, both present
paths and an odd pitch; random cases bend the owner word, the pool, the flags
and the codes. Twelve planted defects — `zero_answer_dropped`,
`owner_negative_fatal_line`, `owner_reuse_skipped`, `index_low_fatal_line`,
`index_high_fatal_line`, `node_stride_wrong`, `node_bias_wrong`,
`bit3_test_dropped`, `decode_pitch_dropped`, `unlock_message_swapped`,
`present_path_swapped` and `answer_not_one` — each diverge at the default count
and at `--count 1`.

d2d draws its floor tiles through its own renderer, so this function has no
counterpart by name; replaced.tsv records it as such.