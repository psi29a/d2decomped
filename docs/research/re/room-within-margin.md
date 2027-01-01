# The room-near test (`FUN_00641930`) — game.exe 1.14d

`FUN_00641930(room, y in EAX, x in EDX, margin in EDI)` answers 1 when a
room's rect is near the test point and 0 when the point lies beyond the margin
on an axis. It is the same reading as `room_reach_test` (`FUN_004c5bd0`,
frontier-ring.md:124), listed in replaced.tsv as "a room's tile rect against a
square round a point; its callers (00641a74, 00641cb0) walk rooms for the
client's view", and missiles.md:93 documents it inside the unit walk as
"rejects a room whose rectangle (`FUN_00619730`) lies beyond a margin from the
test point (the margin's source is not traced)". This note traces it exactly
and records its oracle.

## The call sites

Two xrefs (`XrefsTo 00641930`, measured 2026-12-26): `FUN_00641cb0` (the unit
walk, missiles.md "The unit walk") at `0x641d07` and an unnamed block at
`0x641a74`. Both plant `MOV EDI,0x2` immediately before the call, so the
margin's source is that immediate 2.

## The function

```
00641930  PUSH EBP / MOV EBP,ESP / SUB ESP,0x20 / PUSH EBX / PUSH ESI
00641938  MOV ESI,EAX                     ; the test point's y
0064193a  LEA EAX,[EBP - 0x20]            ; the local rect block
0064193d  PUSH EAX / PUSH ECX             ; (out, room) for the helper
0064193f  MOV EBX,EDX                     ; the test point's x
00641941  CALL 0x00619730                 ; copies the eight dwords at room +0x4c
00641946  MOV EAX,[EBP - 0x20]            ; left (act1-end.md: room rect {x, y, w, h})
00641949  LEA EDX,[EBX + EDI*0x1]         ; x + margin
0064194c  CMP EDX,EAX / JL 0x00641970     ; signed: beyond on x, other order there
00641950  MOV EAX,[EBP - 0x1c]            ; top
00641953  LEA ECX,[ESI + EDI*0x1]         ; y + margin
00641956  CMP ECX,EAX / JGE 0x00641965    ; not beyond on y: answer 1
0064195a  MOV EDX,[EBP - 0x14]            ; height
0064195d  ADD EDX,EAX                     ; top + height
0064195f  SUB ESI,EDI                     ; y - margin
00641961  CMP ESI,EDX / JG 0x00641990     ; beyond on y too: answer 0
00641965  POP ESI / MOV EAX,0x1 / POP EBX / MOV ESP,EBP / POP EBP / RET
00641970  MOV ECX,[EBP - 0x18]            ; width
00641973  ADD ECX,EAX                     ; left + width
00641975  SUB EBX,EDI                     ; x - margin
00641977  CMP EBX,ECX / JG 0x00641990     ; beyond on x too: answer 0
0064197b  MOV EAX,[EBP - 0x1c]            ; top
0064197e  LEA EDX,[ESI + EDI*0x1]         ; y + margin
00641981  CMP EDX,EAX / JGE 0x00641965    ; not beyond on y: answer 1
00641985  MOV ECX,[EBP - 0x14]            ; height
00641988  ADD ECX,EAX                     ; top + height
0064198a  SUB ESI,EDI                     ; y - margin
0064198c  CMP ESI,ECX / JLE 0x00641965    ; answer 1
00641990  POP ESI / XOR EAX,EAX / POP EBX / MOV ESP,EBP / POP EBP / RET
```

The rect comes from `FUN_00619730` (link-portal-coords.md: it copies the eight
dwords at room +0x4c, and zeroes them for a null room; the first four are
{x, y, w, h}, act1-end.md:790). The answer is 0 only when

```
x + margin < left  and  x - margin > left + width      (signed, sums wrap)
or y + margin < top  and  y - margin > top + height
```

With a non-negative span and a margin of at least 0 neither pair can hold —
the same quirk bugs.md records for `room_reach_test` — so the callers' rooms
are admitted unless coordinates or spans wrap. EBX and ESI are saved and
restored; EDI is read only.

## Oracle

`tools/emu/room_within_margin.py` runs `FUN_00641930` whole, `FUN_00619730`
included, with no hook: every case plants a sentinel-filled room block whose
+0x4c holds the case's rect (or passes a null room), then compares the answer
in EAX against a signed model of that formula and checks the register and
stack invariants (EBX / ESI kept, EDI untouched, the room block unwritten).
Fixed cases cover an inside point, one axis' reject through a negative span,
the same on the other axis, a single failed conjunct, a null room under a
negative margin — which does reject — and a wrapped sum where signed and
unsigned orderings part ways; random cases re-roll them. `--mutation-check`
plants six defects in the model (`the_comparisons_are_unsigned`,
`the_axes_are_swapped`, `the_x_reject_uses_or`, `the_margin_sign_is_flipped`,
`the_answer_is_inverted`, `the_null_room_always_passes`). Verified 2026-12-27:
300 cases at the default count, and `--mutation-check` at the default count
and at `--count 1` on seeds 777 and 4242, every mutant caught by a fixed case.
No MPQs are read.