# Clearing a pet's colour when its roster state is 2 (`FUN_00462ca0`) — game.exe 1.14d

`FUN_00462ca0` (`0x462ca0..0x462cf1`, 83 bytes, hidden EBX, plain
`RET`) is called once, from `FUN_00462d00` at `0x462ea3`:

```
00462ca0  PUSH ESI
00462ca1  MOV ECX, EBX
00462ca3  CALL 0x00462930                 ; runs first, ECX the hidden EBX
00462ca8  MOV ECX, dword ptr [EBX + 0x4]
00462cab  PUSH 0x0
00462cad  MOV EDX, 0x7
00462cb2  CALL 0x00478f20                 ; the pet find
00462cb7  MOV ESI, EAX
00462cb9  CMP ESI, -0x1
00462cbc  JZ 0x00462cef                   ; -1: return 0
00462cbe  PUSH EDI
00462cbf  MOV EDX, 0x1
00462cc4  MOV ECX, ESI
00462cc6  CALL 0x00463990                 ; the client find
00462ccb  MOV EDI, EAX
00462ccd  TEST EDI, EDI
00462ccf  JZ 0x00462cea                   ; zero: return 0
00462cd1  MOV ECX, ESI
00462cd3  CALL 0x00478e40                 ; the pet's colour record
00462cd8  CMP dword ptr [EAX + 0x8], 0x2
00462cdc  JNZ 0x00462cea                  ; not 2: return 0
00462cde  MOV ECX, dword ptr [EBX + 0x4]
00462ce1  PUSH 0x0
00462ce3  MOV EDX, EDI
00462ce5  CALL 0x00467410                 ; pet_colour_set
00462cea  POP EDI
00462ceb  XOR EAX, EAX
00462ced  POP ESI
00462cee  RET
00462cef  XOR EAX, EAX
00462cf1  POP ESI
00462cf2  RET
```

The chain is gated three times, in order: the pet find must not
answer `-1`, the client find (`FUN_00463990`, `client_unit_find` in
names.tsv) must not answer zero, and the dword at `+8` of the record
`FUN_00478e40` (`roster_pet_data_by_id`) returns must be `2`. Only
then is `FUN_00467410` (`pet_colour_set`, names.tsv) called, with
ECX `[EBX + 4]`, EDX the client-find answer and a stack word `0` —
clearing the colour. The function always returns `0`.

## Oracle

`tools/emu/pet_colour_gate.py` runs `FUN_00462ca0` as game.exe wrote
it. All five callees are hooked and logged with their ECX, EDX and
stack words, and each returns a scripted value; the colour record's
`+8` is scripted through the case. Fixed cases cover the `-1`
answer, a zero client-find answer, and a colour record of `2` and of
another value; random cases re-roll all of it. `--mutation-check`
plants four defects in the model (`minus_one_gate_dropped`,
`client_gate_dropped`, `colour_value_wrong` and
`colour_set_args_swapped`). Verified 2026-12-26: 200 cases at the
default count, and `--mutation-check` at the default count and at
`--count 1` on seeds 777 and 4242, each mutant caught. No MPQs are
read.
