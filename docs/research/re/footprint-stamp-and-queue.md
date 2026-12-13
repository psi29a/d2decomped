# FUN_00550140 — `footprint_stamp_and_queue`

A unit-adjacent record routine with zero recorded callers (XrefsTo empty, measured
2026-12-10). It takes ECX a pointer to a small structure — [s] a frame block, [s+4]
the unit record, [s+8] a room value, [s+0x10] the queue record, [s+0x14]/[s+0x18] two
stamp words — and has no stack arguments.

## The disassembly (0x550140..0x5501e0)

| Address  | Instruction                                   | Role                                          |
|----------|-----------------------------------------------|-----------------------------------------------|
| 0x55014b | `CALL FUN_0061a1b0([s+8])`                    | room_level_id (names.tsv, combat.md family)   |
| 0x550151 | `CALL FUN_006427f0(level id)`                 | level_act_index → the activity index          |
| 0x55015d | `CALL FUN_0061ab70(...)`                      | five-entry state table; it reads its argument as a byte (CMP AL,5) |
| 0x550162 | `CMP EAX,0xff` / `JLE`                        | above it the log-and-exit path — not run here |
| 0x55018e | `MOV byte ptr [ECX+4],AL`                     | the flag's low byte lands at [[s+4]+0x14]+4   |
| 0x5501af | `CALL FUN_00620a70`                            | unit_stamp_footprint when [s+4] exists and its +0x10 dword is 1 |
| 0x5501d7 | `CALL FUN_005417d0`                           | the QueueEvent helper act1-end.md names; frame parameter (([rec_q+0xdc]>>8) + [[s]]+0xa8 + 1) |

Two quirks worth pinning down. The state-table call receives (saved ECX & ~0xff) |
act&0xff because the function overwrites the low byte of its own pushed-ECX slot and
reads the dword back; FUN_0061ab70 masks to the byte, so only act&0xff reaches the
table. And the return slot is unclaimed: a gated-out exit leaves the mode word the
gate check loaded in EAX, while a queued run rides FUN_005417d0's answer out — with
no callers, nothing consumes either.

## The oracle

`tools/emu/footprint_stamp_and_queue.py` hooks the five callees with their real stack
cleanups (1, 1, 1, 4 and 4 dwords) and checks each call tuple in order, the stored byte
read back from memory and the returned dword. Cases keep flags at or below 0xff; a
null unit record would fault before any later check because the store dereferences it
unconditionally, so cases carry one. Mutants `no_store`, `gate_inverted`,
`queue_frame_minus_one` and `return_zero` plant a dropped store, an inverted mode gate,
a frame parameter without its +1 and a zeroed return; each is caught at the default
count and at `--count 1`.

The structure's field meanings stay descriptive: [s+4] matches the unit-record shape
unit_stamp_footprint expects, and the rest are pinned by how this function reads them.