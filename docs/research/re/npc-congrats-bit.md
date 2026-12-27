# An NPC class's congratulations bit (`FUN_00572470`) — game.exe 1.14d

`FUN_00572470` (`0x572470..0x5724bf`, 69 bytes, fastcall ECX a player-data
record, EDX a MonStats class, plain `RET`) is called once, from
`FUN_00545090` at `0x5450c9`, which tests the answer against zero:

```
00572470  PUSH ESI
00572471  MOV ESI, dword ptr [0x00732734]     ; the {class, bit} row count
00572477  XOR EAX, EAX
00572479  TEST ESI, ESI
0057247b  JLE 0x00572490                      ; count <= 0 (signed): bit 0
00572480  CMP dword ptr [EAX*0x8 + 0x732738], EDX
00572487  JZ 0x005724a0                       ; first row whose class is EDX
00572489  ADD EAX, 0x1
0057248c  CMP EAX, ESI
0057248e  JL 0x00572480                       ; signed, while index < count
00572490  XOR EAX, EAX                        ; no match: bit 0
00572492  PUSH EAX
00572493  MOV EAX, dword ptr [ECX + 0x4]
00572496  MOV ECX, dword ptr [EAX]            ; the second bitfield
00572498  PUSH ECX
00572499  CALL 0x00410b30
0057249e  POP ESI
0057249f  RET
005724a0  MOV EAX, dword ptr [EAX*0x8 + 0x73273c] ; the matching row's bit
005724a7  PUSH EAX
005724a8  MOV EAX, dword ptr [ECX + 0x4]
005724ab  MOV ECX, dword ptr [EAX]
005724ad  PUSH ECX
005724ae  CALL 0x00410b30
005724b3  POP ESI
005724b4  RET
```

The table at `0x732738` holds `{class, bit}` rows of 8 bytes, counted by
the signed dword at `0x732734` (35 rows in the shipped data, per
unit-sounds.md). The first matching row wins; a zero or negative count
and an absent class both fall through with bit 0. The bit is tested in
`FUN_00410b30` on `**[ECX + 4]` — the player's second bitfield, reached
through the record's `+4` pointer — pushed as `(bitfield, bit)` with
`RET 8`: `byte[ptr + (bit >> 3)] & mask[bit & 7]`, where the mask table
at `0x6ce268` holds `1 << i` and the shift is arithmetic (`SAR`). The
answer is that masked byte, nonzero exactly when the bit is set.

## Oracle

`tools/emu/npc_congrats_bit.py` runs both functions as game.exe wrote
them; neither touches another callee, so nothing is hooked. The
class/bit table, the count, the player record and its bitfield come
from the case, and the mask table is checked once against `1 << i`.
Fixed cases cover a first and a last match, a duplicate class, an
absent class, a zero and a negative count, and bits in the first and
second bitfield bytes; random cases re-roll all of it.
`--mutation-check` plants four defects in the model (`last_match`,
`absent_bit_one`, `count_guard_dropped` and `bit_from_class`).
Verified 2026-12-26: 200 cases at the default count, and
`--mutation-check` at the default count and at `--count 1` on seeds 777
and 4242, each mutant caught. No MPQs are read.

`quest_packets.py` only hooked `FUN_00572470`; this oracle runs it and
`FUN_00410b30` for real.
