# FUN_00650c60 — `repath_move_request`

The re-path request a position correction turns into. Position-correction.md's
table sends "a monster re-paths from where it is to the reported point" here, and
net-packets.md reads the same call shape as the resync; the second caller is
`FUN_00463180` at 0x4631e2 (XrefsTo 2026-12-17).

## The disassembly (0x650c60..0x650ca0, RET 0x14 — five stack dwords)

| Address   | Instruction                            | Reading                                        |
|-----------|----------------------------------------|------------------------------------------------|
| 0x650c63  | `MOV AX,[EBP+0x14]` / `MOV CX,[EBP+0x18]` | the low words of args 4 and 5                |
| 0x650c6b  | `MOV [EBP+0x14],AX`                    | no change to arg4's low word                   |
| 0x650c6f  | `MOV EAX,[EBP+0x10]`                   | arg3 (the room)                                |
| 0x650c76  | `MOV [EBP+0x16],CX`                    | arg5's word lands over arg4's high half        |
| 0x650c7a  | `MOV EDX,[EBP+0x14]`                   | the packed pair                                |
| 0x650c7d  | `PUSH EDX` / `PUSH EAX`                | the pair and the room on the stack             |
| 0x650c7f  | `MOV EAX,ESI`                          | arg1 in EAX                                    |
| 0x650c81  | `CALL FUN_00650910`                    | the record mover, two stack words              |
| 0x650c86  | `TEST EAX,EAX` / `JZ` return           | a zero answer returns 0                        |
| 0x650c8f  | `MOV dword ptr [ESI+0x38],0xf`         | the nonzero arm stamps arg1's +0x38            |
| 0x650c9b  | `MOV EAX,1` / pop / `RET 0x14`         | and returns 1                                  |

So the packed pair is `((arg5 & 0xFFFF) << 16) | (arg4 & 0xFFFF)` — arg4's high
word is dropped — and it travels on the stack beside the room while arg1 rides in
EAX into `FUN_00650910`. The helper's body reads the record at EAX (`+0x30` gate,
shape words `+2`/`+6`, occupancy through `FUN_0064eba0`) and compares the pair
against its subtile words; that mover is a separate trace (grid-entry-
relocate-validated.md covers its validated sibling at 0x650ca0).

## The callers

`FUN_004804e0`'s re-path arm pushes the filler `PUSH EBX` plus four dwords — arg1
is `[unit+0x2c]`, the unit's path pointer (position-correction.md: "the unit's
path pointer at `unit+0x2c`, the unit, the cell, the x and the y"). The stamp at
`+0x38` therefore lands on that object.

## The oracle

`tools/emu/repath_move_request.py` hooks the mover (two stack words popped) and
records what crosses into it — EAX plus the two stack arguments — then runs the
real packing and branching: fixed cases cover a nonzero answer, dirty high words,
zero coordinates and a zero answer; random cases bend the five arguments. Five
planted defects — the coordinate halves swapped, neither masked, the helper's
stack arguments swapped, the stamped word 0xe instead of 0xf, the zero arm still
stamping — each diverge on a fixed case at both `--count 60` and `--count 1`.