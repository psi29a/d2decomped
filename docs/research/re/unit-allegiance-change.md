# FUN_00463c00 — `unit_allegiance_change`

collision.md's batch-22 section (the client unit lists around 0x463b80) documents
this function: "fastcall ECX unit, **DL** old byte, stack new byte popped by
`RET 4`: a null or non-monster (`*unit != 1`) unit, or old equal to new, returns.
With a room from `FUN_00620bb0`: new == 2 calls `FUN_00619ee0(room)` and
`FUN_00649ca0(unit)` and returns; otherwise old == 2 calls `FUN_00619f20(room)`,
then `FUN_00649ca0(unit)`. So value 2 of the monster's allegiance byte maintains
a per-room counter (the increase and decrease function names are the decompile's)
and the collision width is refreshed on each change that passes the checks above.
Only caller: `FUN_004d9d70`." state-stat-apply.md gives that caller's context:
stat 0xac (172), alignment — "player 0x61, state 105 (alignment) with stat 172"
— goes to this function with the old byte in DL and the new value pushed
(0x4d9e01..0x4d9e0a).

## The disassembly (0x463c00..0x463c55)

| Address   | Instruction                                | Reading                                              |
|-----------|--------------------------------------------|------------------------------------------------------|
| 0x463c05  | `MOV ESI,ECX` / `TEST`                     | a null unit answers without further calls            |
| 0x463c0a  | `MOVZX EDI,[EBP+8]` / `MOVZX EBX,DL`       | both bytes are zero-extended before any compare      |
| 0x463c13  | `CMP dword [ESI],1` / `JNZ`                | the unit must be a monster (type word 1)             |
| 0x463c18  | `CMP EBX,EDI` / `JZ`                       | equal bytes change nothing                           |
| 0x463c1d  | `PUSH ESI` / `CALL 0x00620bb0`             | unit_room; a null answer returns                     |
| 0x463c26  | `CMP EDI,2` → `CALL 0x00619ee0`            | new == 2 runs the decompile's increase on the room   |
| 0x463c3e  | `CMP EBX,2` → `CALL 0x00619f20`            | old == 2 (and new not) runs the decrease             |
| 0x463c49  | `PUSH ESI` / `CALL 0x00649ca0`             | unit_path_repattern runs whenever a room came back —  |
|           |                                             | including when neither byte is 2 (both arms converge)|

One detail beyond the collision.md wording: the "and returns" on the new == 2 arm
only skips the decrease test — `unit_path_repattern` runs on both arms, so any
change that passes the gates refreshes the path width. The returned EAX is
whatever `unit_path_repattern` leaves; nothing else survives beyond the answer
(EBX/ESI/EDI are pushed and restored).

## The oracle

`tools/emu/unit_allegiance_change.py` hooks `FUN_00620bb0`, `FUN_00619ee0`,
`FUN_00619f20` and `FUN_00649ca0` (one stack word each), logs the tagged call
sequence with its argument words, scripts the room answer and the repattern's
answer, and checks the returned EAX, the post-call ESP after `ret 4` and the
incoming EBX/ESI/EDI sentinels. Fixed cases cover null unit, non-monster type,
equal bytes (with high-half garbage to pin the zero-extension), a null room, the
increase and decrease arms and the neither-is-2 arm; random padding runs to
`--count` (default 60). Six planted defects — type gate dropped, equality gate
dropped, null room treated as present, counter branches swapped, repattern
skipped when neither byte is 2 and a wrong final answer — each diverge on a
fixed case.