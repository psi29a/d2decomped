# FUN_0046c320 — `unit_scatter_critters`

The scatter spawn around one unit: it picks up to a caller-given count of critters
near that unit's position, each classed by the record a MonStats row names. The
signature is fastcall — ECX a unit, EDX an index into the row table, the count on
the stack — with `RET 4`, and the range 0x46c320..0x46c457 holds 312 bytes. XrefsTo
on 2026-12-15 found two call sites: `FUN_004ad5f0` (Duriel's mode-0xc handler, which
passes class 0xe3 with count 4, collision.md) and `FUN_004bcbb0` (the opened-object
path, which passes 0x153 or 0x97 depending on Parm7==0xff with count 4, objects.md).
critters.md leaves this function unread; its room-level sibling `FUN_0046c1a0` has
the same shape.

## Table walk: index to row word to record

The table base sits at `[DAT_00744304]`. The signed class index is compared against
the count at +0xa80 (`JGE` exits), the row pointer comes from +0xa78, and rows are
0x1a8 bytes apart; the record word is the sign-extended one at row +0x18. A negative
word exits, a word at or above the bound at +0xa98 exits (`JGE`), and the record
itself is `[[DAT_00744304]+0xa90] + word*0x134` with a null check:

    0046c340  MOV ECX,[0x744304]        ; the table base
    0046c346  CMP EDI,[ECX + 0xa80]     ; signed, the row count
    0046c34c  JGE exit
    0046c352  MOV EAX,[ECX + 0xa78]     ; rows
    0046c35e  MOVSX EAX,WORD[EAX + EDI*1 + 0x18]   ; the record word
    0046c36b  CMP EAX,[ECX + 0xa98]     ; signed bound
    0046c377  IMUL EAX,EAX,0x134        ; the secondary record stride
    0046c37d  ADD EAX,[ECX + 0xa90]     ; the record base pointer
    0046c385  MOV [EBP-0xc],EAX         ; kept for the spot check below

`unit_pos` (FUN_00620870, `CALL` at 0x46c393) runs once after a valid record and
leaves x at `[ebp-0x18]`, y at `[ebp-0x14]`; the loop re-reads those two dwords per
attempt, with the base values staying fixed for the run.

## The seed pair: two multiplies, not one LCG step

Each attempt advances the dword pair at unit +0x20/+0x24 through blocks A and B
(0x46c3a0..0x46c3f8). Block A multiplies lo by 0x6ac690c5, adds hi to the product's
low word with `ADC` taking the carry into the high word, then reduces that sum mod 5
with the 0xcccccccd trick (`SHR EDX,2`, times 5, subtract); the remainder shifts x by
-2..+2. Block B multiplies the sum by the same constant, adds block A's carried word
into its low half, stores the new pair back and reduces it mod 5 to shift y. The
resulting offset math is exactly `(v - 5*((v*0xcccccccd)>>32 >> 2))` on each of the
two fresh low words:

    0046c3a8  MUL EDX                   ; lo * 0x6ac690c5 -> EDX:EAX
    0046c3b3  ADD ECX,EAX               ; + hi, carry into EDI via ADC below
    0046c3bc  MUL ECX                   ; sum * 0xcccccccd
    0046c3be  SHR EDX,2
    0046c3c1  LEA EAX,[EDX + EDX*4]     ; (sum mod 5) as 5q
    0046c3c6  SUB EDX,EAX               ; x's remainder
    0046c3cb  LEA EBX,[EDX + EAX - 2]   ; x_att = x + remainder - 2

The pair is stored before the offsets are used (writes at 0x46c3e0 and 0x46c3f3), so
a caller that re-reads unit +0x20/+0x24 after this function sees the last attempt's
pair — the oracle keeps that as an observable.

## The chained probe, the spot check, the spawn

The attempt body calls `FUN_00463740` (room-level cell probe) at 0x46c402. One detail
from the frame matters: ECX there is `[ebp-4]`, which holds the room on the first
attempt and then each later attempt's own previous probe answer — `MOV [EBP-4],EAX`
at 0x46c417 overwrites the room slot before the loop comes back around. The x goes in
EDX and y rides the stack:

    0046c3fc  MOV ECX,[EBP-4]           ; room first, then the previous answer
    0046c400  MOV EDX,EBX               ; x_att
    0046c402  CALL FUN_00463740         ; (prev, x, y) -> the answer

`FUN_0064d9b0` (0x46c41a) then tests that answer against the cell: ECX the record,
the probe answer, x_att, y_att, the sign-extended byte at record +8 and the immediate
0x3f11 — critters.md calls this "free for the size under mask 0x3f11". `TEST ax,ax`
decides on the low word only: zero spawns via `FUN_00466730` (index ECX, x_att EDX,
y_att then 1 then 0 on the stack) and decrements the caller's count slot with
`SUB DWORD[EBP+8],1`; a nonzero low word spends the attempt with nothing spawned.

The loop ends on the signed `JLE` after that decrement (count at or below zero) or
once ten attempts have run (`CMP EAX,0xa` against the counter at `[ebp-8]`, which
increments at the bottom rather than the top). One edge worth keeping: a count of
zero still runs one attempt before either check fires.

## Oracle

`tools/emu/unit_scatter_critters.py` replays this function under unicorn with hooked
`unit_room`, `unit_pos`, cell probe, spot check and critter make, and diffs an event
list plus the final seed pair against a Python transcription of the blocks above.
The nine mutants it plants — offset minus one, swapped coordinates, forced-zero or
forced-create answers, a nine-attempt cap, single-read state, a zeroed mask, dropped
carries and a fixed probe answer — are caught by case 0, 1, 7 or 8 depending on the
deviation. Measured 2026-12-15 on game.exe sha256 631066c1…adaaf; gaps status:
oracle.