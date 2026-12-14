# FUN_0061b490 — `room_depth_visit`

One step of the near-list walk: visit a room2 at a depth, run that depth's
callback when its counters are clear, then bump the counter. drlg.md:1548 reads
"FUN_0061b490 walks the new room (BL = 0) and FUN_0061b390 its near list three
deep … a callback (table 0x744384, by depth) runs only when the room's status is
≥ that depth and no counter at that depth or shallower is set yet. Then the
counter goes up", and monsters.md:140 gives the same walk with the counters at
room2 +0xc and the status at +0x44.

The room arrives in EDI and the depth in BL. `XrefsTo 0x61b490` lists two call
sites, measured 2026-12-14: `FUN_0061b6f0` at 0x61b701 and
`d2d_room_tile_ref_inc_if_zero` (`FUN_0061b640`) at 0x61b67e.

## The disassembly (0x61b490..0x61b4e3)

| Address  | Instruction                                | Role                                                          |
|----------|--------------------------------------------|---------------------------------------------------------------|
| 0x61b490 | `MOV ECX,[EDI+0x58]` / `MOVZX EAX,BL` / `ADD AL,0x1` | the level chain and the depth one deeper            |
| 0x61b498 | `PUSH ESI` / `PUSH EAX`                    | the caller's ESI kept aside, then the depth word              |
| 0x61b49c | `MOV EAX,[ECX+0x1b4]` / `MOV ECX,[EAX+0x478]` | two links down to the level pointer                      |
| 0x61b4a8 | `CALL FUN_0061b390`                        | the near-list walk: ECX the level, EDX the room, `RET 0x4`    |
| 0x61b4ad | `MOVZX ECX,[EDI+0x44]` / `MOVZX ESI,BL` / `CMP ECX,ESI` / `JL` | the status byte below the depth skips to the bump |
| 0x61b4be | `LEA ECX,[EDI+0xc]` / `CMP word ptr [ECX],0x0` / `JNZ` | the counter scan: the first counter that is set ends it |
| 0x61b4cf | `CMP EAX,ESI` / `JLE`                      | the scan runs from 0 to the depth, the depth's own counter in |
| 0x61b4d1 | `MOV EDX,[ESI*4+0x744384]` / `MOV ECX,EDI` / `CALL EDX` | the callback for that depth                    |
| 0x61b4dc | `ADD word ptr [EDI+ESI*0x2+0xc],0x1`       | the counter at the depth goes up on each path out of the body |
| 0x61b4e2 | `POP ESI` / `RET`                          | the `PUSH ESI` and the walk's `RET 0x4` bracket the frame     |

The answer is whatever the last call left in EAX: the walk's answer when the
status is below the depth, the index of the first set counter when the scan
stops early, and the callback's answer when it runs (the scan leaves depth + 1
in EAX on the way). The table at 0x744384 was read on 2026-12-14 and holds
0x61b2c0, 0x61b2d0, 0x61bb10, 0x61b320, 0x61b530, 0x61b540, 0x61b550 and
0x61b560 for depths 0 to 7, then 0; drlg.md:1552 names depth 3 as
`FUN_0061b320`, depth 2 as `FUN_0061bb10` and depth 1 as `FUN_0061b2d0`.

## The oracle

`tools/emu/room_depth_visit.py` builds the room with its two-level pointer chain
(+0x58, then +0x1b4, then +0x478) in the heap, hooks `FUN_0061b390` and the eight
table entries as recorders that also script their answers, and checks the
recorded calls in order, the answer, the counter the visit leaves behind, the
stack the plain `RET` takes and the preserved EBX/ESI/EDI/EBP. Run it as
`cd tools/emu && .venv/bin/python room_depth_visit.py --exe <game.exe>
--mutation-check`: `ok: 32 cases for FUN_0061b490 room_depth_visit` with 14
`caught` lines and `mutants ok`, and the same 14 at `--count 1` (`ok: 10 cases`).
The mutants `walk_skipped`, `depth_argument_not_bumped` and
`walk_room_and_level_swapped` bend the walk call; `status_test_dropped`,
`status_test_inverted` and `status_read_as_a_word` bend the status test;
`counter_scan_starts_at_one`, `counter_scan_excludes_the_depth` and
`counter_test_inverted` bend the scan; `callback_not_called` and
`callback_index_off_by_one` bend the callback;
`answer_ignores_the_callback` bends the answer; and `counter_not_incremented`
and `counter_increment_at_the_wrong_slot` bend the bump.

Fixed cases cover the depths 0 to 3 with clear counters, a status below the
depth, a shallow counter set, the depth's own counter set, a status word whose
high half is set with the low byte clear, depth 7 and a room with counters at
both ends of the range.