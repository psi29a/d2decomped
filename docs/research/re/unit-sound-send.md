# A unit's sound packet (`FUN_00571740`) — game.exe 1.14d

`FUN_00571740` (`0x571740..0x571787`, 72 bytes, fastcall ECX a unit,
EDX a client record, plain `RET`) is called from four sites:
`FUN_00580860` at `0x580917`, `FUN_00581ad0` at `0x581b07`,
`FUN_00585f60` at `0x586000` and `FUN_00598220` at `0x598369`:

```
00571740  PUSH EBP / SUB ESP, 8 / PUSH EBX, ESI, EDI
00571746  MOV ESI, ECX                    ; the unit
0057174b  MOV EDI, dword ptr [ESI + 0x70] ; its owner
0057174e  TEST EDI, EDI
00571750  MOV EBX, EDX                    ; the client record
00571752  JZ 0x00571760                   ; a zero owner sends at once
00571754  PUSH 0x0
00571756  PUSH EBX
00571757  CALL 0x00537860                 ; the client record's owner
0057175c  CMP EAX, EDI
0057175e  JNZ 0x00571781                  ; any other answer sends nothing
00571760  MOV EAX, dword ptr [ESI + 0xc]  ; the unit id
00571763  MOV CX, word ptr [ESI + 0x6e]   ; the sound code
00571767  MOV dword ptr [EBP - 6], EAX    ; packet +2: the id
0057176c  MOV word ptr [EBP - 2], CX      ; packet +6: the code
00571770  LEA EDX, [EBP - 8]
00571773  MOV ECX, EBX
00571775  MOV byte ptr [EBP - 8], 0x2c    ; packet +0: the opcode
00571779  MOV byte ptr [EBP - 7], AL      ; packet +1: the low byte of *unit
0057177c  CALL 0x0053d780
00571781  POP EDI / POP ESI / POP EBX / MOV ESP, EBP / POP EBP / RET
```

So the packet is 8 bytes — `0x2c`, the low byte of `*unit`, the dword
id at `unit + 0xc`, then the word sound code at `unit + 0x6e` — and
`FUN_0053d780` (`scmd_copy_8`, names.tsv row `0053d780`) copies it
into the client record's queue through `FUN_0053b280`. The resolver
`FUN_00537860` is a stack call `(record, 0)` returning the unit behind
the client record; it is not called at all for a zero owner. The
answer is not read and the function returns nothing; char-panel.md
reads the send as the level-up sound (code 2, Sounds.txt 7) to the
levelling player only.

## Oracle

`tools/emu/unit_sound_send.py` runs `FUN_00571740` as game.exe wrote
it, hooking only its two callees: `FUN_00537860` (two stack words)
returns a scripted owner answer, and `FUN_0053d780` (fastcall) records
the ECX it is handed and the 8 packet bytes. Fixed cases cover a zero
owner, a resolver answer equal to and different from the owner, and a
code word past one byte; random cases re-roll the unit fields and the
resolver answer. `--mutation-check` plants six defects in the model
(`owner_zero_skipped`, `resolver_gate_dropped`,
`resolver_args_swapped`, `send_ecx_wrong`, `packet_type_from_id` and
`packet_opcode_wrong`). Verified 2026-12-26: 200 cases at the default
count, and `--mutation-check` at the default count and at `--count 1`
on seeds 777 and 4242, each mutant caught. No MPQs are read.

`unit_state_burst.py` and `drops.py` only hooked `FUN_00571740`; this
oracle runs it for real.
