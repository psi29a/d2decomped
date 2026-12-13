# act_status_lists_init — FUN_0061b7e0 (game.exe 1.14d)

`FUN_0061b7e0` seeds the four room2 status lists of an act struct. It takes one
thiscall pointer in ECX — an act, which `drlg.md`'s caller passage describes as a
0x48c-byte allocation — and makes no ESP adjustment:

```asm
0061b7e0  XOR EDX,EDX                    ; k = 0
0061b7e2  LEA EAX,[ECX + 0xa0]           ; first head at act + 0xa0
0061b7f0  MOV byte ptr [EAX + 0x44],DL   ; status byte = k
0061b7f3  MOV dword ptr [EAX + 0x1c],EAX ; empty-list links: head points to itself
0061b7f6  MOV dword ptr [EAX + 0xe8],EAX
0061b7fc  ADD EDX,0x1
0061b7ff  ADD EAX,0xec
0061b804  CMP EDX,0x4
0061b807  JC 0x0061b7f0                  ; k = 0..3
0061b809  RET
```

`drlg.md` (room2 statuses) records the layout: a room2 sits in one of five status
lists — four live ones at `act + 0xa0 + k * 0xec` with links at +0x1c and +0xe8,
the fifth being "no list" when the byte at +0x44 reads 4. The depth stored per
head is 0..3 for statuses 1..4 of the room2; this function initialises them to
the empty form, with both links pointing back at the head.

It reads no field besides ECX itself, calls nothing and imports nothing; it leaves
EAX on the address just past the fourth head (`act + 0xa0 + 4 * 0xec`). `XrefsTo`
on 2026-12-13 lists one caller, `d2d_outdoor_data_act_seed` at 0x642f23, which
allocates the act, seeds it, then calls FUN_0061b7e0 and FUN_00678ad0 (act
placement).

## Oracle

`tools/emu/act_status_lists_init.py` runs game.exe 1.14d's own code against a
write-hook trace of the twelve stores it performs, plus the returned EAX; the
model rebuilds them from the offsets above. The function takes no meaningful
input beyond ECX, so each case varies only where the emulator places the act
buffer and the trace lands at the same addresses relative to it.

Six mutants are planted in the model: `loop_count_off_by_one` (three heads),
`record_stride_wrong` (0xf0 stride), `base_offset_wrong` (+8 base),
`link_write_order_swapped`, `status_byte_off_by_one` and `second_link_dropped`.
The structural ones fire on the first fixed case, so a single-case mutation run
covers the set.

Trace date: 2026-12-13.