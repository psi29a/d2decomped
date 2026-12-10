# FUN_005dcef9 — `rooms_near_player_scan`

The body of a unit-search entry, traced last in the batch. XrefsTo reports its only
reference as a CONDITIONAL_JUMP from FUN_005dcee0 @ 0x5dcef1 (measured 2026-12-10) —
a fall-through into this region rather than an external caller: EBP is the outer
function's frame, EAX arrives in the register, and four dwords at
[EBP+8]/[EBP+0xc]/[EBP+0x10]/[EBP+0x14] are its arguments. The epilogue resets ESP from
EBP, pops the outer saved EBP and returns with 0x10 of argument cleanup, so this entry
builds no frame of its own; the oracle supplies EBP on a fake frame whose +4 slot
holds RET_MAGIC.

## The disassembly (0x5dcef9..0x5dcf67)

| Address  | Instruction                                   | Role                                          |
|----------|-----------------------------------------------|-----------------------------------------------|
| 0x5dcf00 | `CALL FUN_00619790(ECX, EDX, EAX)`            | near rooms: fills the room list at [EBP-0xc] and its count at [EBP-8] from the query in EAX |
| 0x5dcf12 | `JBE` exit                                     | no rooms, zero comes back                      |
| 0x5dcf1a | two reads off each room entry                  | +0x78 its unit count, +0x48 an array of pointers |
| 0x5dcf2c | `CALL FUN_00537860(ECX=unit, 0)`               | the client-player lookup (two-dword cleanup)   |
| 0x5dcf40 | `CALL dword ptr [EBP+0x14]`                    | the frame's function-pointer parameter with ECX/EDX from [EBP+8]/[EBP+0xc], stack args the client result and the third dword |
| 0x5dcf45 | `JNZ` exit                                     | the first nonzero callback answer rides out    |

Both loops run to completion past zero, so a scan that reaches the end returns zero;
the shared counter at [EBP-4] steps the outer room index only.

## The oracle

`tools/emu/rooms_near_player_scan.py` hooks near rooms (three-dword cleanup, filling
both output pointers the way tools/emu/act5_search.py does), the client lookup (two)
and FUN_005dd220 as the callback target — hooked so no real body runs here and nothing
else in the process reaches it. It simulates both loops against the model, comparing
room iteration, each unit pointer, client answers popped in call order, the callback
tuples and the returned dword. Mutants `inner_bound_ge`, `client_inverted` and
`cb_result_ignored` plant one extra inner iteration per room, flipped truth for the
client answer and a dropped early return; each is caught at the default count and at
`--count 1`.

The room entry's +0x48/+0x78 pair matches no named struct yet; the shape mirrors what
tools/emu/act5_search.py builds for its own room fixtures.