# A state's end (`FUN_004d9f40`) — game.exe 1.14d

`FUN_004d9f40(unit, state)` — fastcall (ECX the unit, EDX the state), plain
`RET` — runs what a state's end does: its remfunc and Chilling Armor's event
taken off (states.md "Plumbing d2d does its own way", which lists it beside
net-packets.md:486's C→S 0xa9 handler). function-ids.md:53 pins the remfunc
table to this function. Its one caller is `FUN_0045ef60` at `0x45ef7e`
(`XrefsTo 004d9f40`, measured 2026-12-27). This note records the exact trace
and its oracle.

## The function

```
004d9f40  PUSH EBX / MOV EBX,ECX          ; unit
004d9f43  TEST EBX,EBX / JZ exit          ; a null unit: nothing runs
004d9f4a  TEST ESI,ESI / JL exit          ; (ESI = state) below zero: nothing runs
004d9f4e  MOV EAX,[0x00744304]            ; the merged data block (states_row.py)
004d9f53  CMP ESI,[EAX + 0xc4] / JGE exit ; state at or above the States.txt count
004d9f5b  MOV EDX,[EAX + 0xbc]            ; the rows base
004d9f61  SHL ECX,4 / SUB ECX,ESI / LEA EDI,[EDX + ECX*0x4]   ; row = base + state * 0x3c
004d9f70  MOVZX EAX,[EDI + 0x1c]          ; the remfunc word (States.txt `remfunc`)
004d9f77  JL / CMP AX,0x1e + JGE skip     ; outside 0..0x1d: no callback
004d9f82  MOV EAX,[EAX*4 + 0x72a710]      ; the remfunc table (function-ids.md:53)
004d9f8b  JZ skip                         ; an empty entry calls nothing
004d9f91  CALL EAX                        ; fastcall: ECX the unit, EDX the state
004d9f93  CMP word ptr [EDI + 0x30],0 / JL exit   ; the gate below zero stops here
004d9f9c  CALL 0x006256b0                 ; stdcall, two stack words: unit's stat list for the state
004d9fa3  JZ exit                         ; no stat list: nothing to take off
004d9fad  CALL 0x004dc190                 ; ECX unit, EDX 1, stack state — unit_event_remove (names.tsv)
```

The row layout is states_row's (`FUN_00452040`): stride `0x3c`, `remfunc` at
+0x1c below the setfunc word at +0x1a (function-ids.md:52). The remfunc check
zero-extends then tests the sign of the low half, so any word outside 0..0x1d
takes no callback; in range, `MOVSX` re-sign-extends before indexing the thirty
entries at DAT_0072a710.

## Oracle

`tools/emu/state_end.py` runs `FUN_004d9f40` as game.exe wrote it; the data
block pointer, count and rows are planted around a filler-filled row carrying
the case's own words, the thirty remfunc table entries point at three logged
stub-region slots, and the two callees are hooked. Every case compares the
ordered call log — which callback fired, the stat-list lookup's arguments and
the event removal's — and the EBX / ESI / EDI and stack invariants. Fixed cases
cover a full end, a state at the count, a negative state, an out-of-range
remfunc, an empty table entry, a negative gate, a null unit and a stat list
that does not exist; random cases re-roll them. `--mutation-check` plants six
defects in the model (`the_remfunc_field_moves`,
`the_null_unit_is_not_rejected`, `the_remove_flag_moves`,
`the_statlist_argument_order`, `the_cb_loses_the_state`,
`the_stat_gate_field_moves`). Verified 2026-12-27: 308 cases at the default
count, and `--mutation-check` at the default count and at `--count 1` on seeds
777 and 4242, every mutant caught by a fixed case. No MPQs are read.