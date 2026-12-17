# FUN_0058bec0 — `ancient_put_back`

One made Ancient of the Rite of Passage, put back. The sweep that calls it,
FUN_0058c000 (quests-act5.md:405 "the Ancients still made are removed, the marks
cleared", and :243 "puts it back (`FUN_0058c000`)"), loops over the three ids of
the quest record's +0x20 table behind the flag bytes at +0x2c, passes the game
pointer through in EBX (its own first stack word) and an Ancient id in EDI, and
takes the answer as a boolean: on 1 it drops both the made (+0x40) and alive
(+0x44) counts, on 0 it runs FUN_00543140 instead. XrefsTo on 2026-12-17 lists
that one caller at 0x58c022 (/tmp/t532_xref.txt). d2d ports the sweep as
`World::rite_put_back` (components/game/world/quests/act5.cpp) and leaves this
per-entry helper unported.

## The disassembly (0x58bec0..0x58bf39)

Entry: EBX the game word, EDI the Ancient's id; no stack argument, plain RET.
The frame is `PUSH EBP / SUB 0x20 / PUSH ESI / PUSH EDI`, so the saved-EDI slot
sits at `[F-0x2c]` and a 12-word mode buffer lives at `[EBP-0x20]`.

| Address   | Instruction                          | Reading                                                |
|-----------|--------------------------------------|--------------------------------------------------------|
| 0x58becf  | `MOV EDX,1; MOV ECX,EBX`, no pushes  | find (game in ECX, type 1, id from the stack): the callee's first stack word lands on this frame's saved-EDI slot, so the id travels through it |
| 0x58bedc  | `XOR AL,AL`                          | an Ancient not found answers 0                         |
| 0x58bee4  | `CALL 0x639df0`                      | the state test (unit, 0x36): does this Ancient carry global state 0x36 |
| 0x58beef  | `XOR EDX,EDX; MOV ECX,ESI`, no pushes | FUN_005544b0(unit, 0): clears that state at its head (unit_set_state_checked) and detaches the +0x80 link; its answer is unused |
| 0x58bef7  | `PUSH ESI; CALL 0x620bb0`            | unit_room(unit); a zero room skips to the exit          |
| 0x58bf07  | `CALL 0x5a7e60`                      | FUN_005a7e60(unit, 12, &buf) builds the mode record on the stack buffer (answer unused) |
| 0x58bf13  | `CALL 0x5a7c20`                      | FUN_005a7c20(game, &buf, 1) runs it — the pair names.tsv 00573c00 uses to run a mode record |
| 0x58bf1c  | `PUSH EDI; PUSH 1; PUSH ESI`, RET-4 callee | a second unit_room(unit): two words stay on the stack because the callee pops one |
| 0x58bf22  | `PUSH EAX; CALL 0x61a270`            | FUN_0061a270(room, x, y) (RET 0xc) reads those leftover words: its event node carries x=1 and y=id on the room's +0x18 list (drlg.md:1879) |
| 0x58bf28  | `CALL 0x623830`                      | detaches the map (the wording item_unit_free's row uses) |
| 0x58bf2e  | `CALL 0x64c370`                      | removes it from the room; that answer's upper word survives — the exit is `MOV AL,1`, so EAX = (answer & 0xffffff00) \| 1 |

The caller reads the answer as a boolean, 1 for a hit and 0 for a miss; the
function nevertheless returns the surviving upper bits, recorded here.

## The oracle

`tools/emu/ancient_put_back.py` calls it through `machine.call` with EBX and EDI
as sent and hooks the nine callees: find logs its registers and the id word read
back out of the saved-EDI slot, the state test and unmake log their arguments,
unit_room answers per call from a scripted pair, the mode record runs through
two logging hooks, and the room event logs (room, x, y). The model predicts both
stack tricks — the id through the saved slot and the leftover words as the event
node's x=1/y=id — plus the buffer address at `[entry ESP - 0x24]` (machine.call's `base - 0x28`) and the final
EAX formula. Five fixed cases cover a miss, the state present with its unmake,
the state absent, a found-but-roomless Ancient and the plain hit with its room; random
padding brings the total to 60. Six planted defects — a miss answering 1, the
state test call dropped, an unmake run without the state, a roomless Ancient
still worked on, the record carrying the wrong mode and the event node's x/y
zeroed — each diverges on a fixed case; caught at the default count and at
`--count 1` (/tmp/t532_mc_default.txt, /tmp/t532_mc1.txt). No counterpart in
d2d: this per-entry helper is not ported as one function.