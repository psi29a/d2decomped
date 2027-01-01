# The current-frame event probe (`FUN_005cdd30`) — game.exe 1.14d

`FUN_005cdd30(ECX unit)` answers with an animation event byte for the
unit's current frame, or 0. skills-frontier.md already records it as an
instruction-level observation ("repeatedly inspects the current frame, never
later ones"); this note records the full body trace and its dedicated
oracle. It has one xref, measured 2026-12-27: `0x5cdf59` in `FUN_005cdf10`.
The helpers are the unit-sequence readers units.md documents: `FUN_006633b0`
the sequence word (0 without one), `FUN_006633d0` its length (rows << 8) and
`FUN_006634c0` a frame's event.

## The function

```
005cdd3b  PUSH unit / CALL 0x006633b0         ; the sequence query, ret 4 pops the push
005cdd43  TEST EAX,EAX / JZ data path
          ; --- sequence path ---
005cdd46  CALL 0x006633d0                     ; EDI = the length word
005cdd4d..005cdd56  position = [unit+0x38] >> 8 (SAR); EBX = position + 1;
                    SAR EDI,8; CMP/ JGE end   ; signed: no question when the
                                              ;   position already reaches the length
005cdd5d  EAX = position << 8                 ; the frame word goes back with its low byte re-zeroed
loop:
005cdd71    CALL 0x006634c0                   ; [unit+0x30], EAX, &local: ret 0xc;
                                              ;   every pass asks about the SAME offset
005cdd7b    local != 0 -> return it (MOVZX-free: the dword as is)
005cdd7d    EBX++; JL loop                    ; until the length expires, then 0
          ; --- data path (no sequence) ---
005cdd8d..005cdd9f  EAX = [unit+0x48] >> 8 (SAR), unsigned-compared against
                    the dword count at [unit+0x50]+8; above it: return 0
005cdda1..005cdda6  index = [unit+0x44] >> 8; signed JGE end when index + 1 >= limit
005cdda8    CL = byte [[unit+0x50] + 0x10 + index]
loop:
005cddb2      CL != 0 -> return it (MOVZX)
005cddb4      EDX++; JL loop                  ; the load never repeats: a zero byte
                                              ;   spins the counter and returns 0
```

So both paths look at one frame — the current one — and their loops only
count: the sequence path re-asks `FUN_006634c0` about the unchanged start
frame until it answers non-zero, the data path re-tests the same byte. The
gates differ in kind: the count check is unsigned (`JA`), the index gates are
signed (`JGE`).

## Oracle

`tools/emu/current_frame_event.py` runs `FUN_005cdd30` as game.exe wrote it
with the three helpers hooked as scripted black boxes and every question
logged with its base and offset. Fixed cases cover a returned byte, the
exclusive index gate, swapped gate words, a noisy position word (the offset
keeps its `<< 8`), an all-zero run of repeated questions, a position that
reaches the length, a zero answer followed by a non-zero one, and both paths
carrying data; random cases re-roll them. Each case diffs the return value,
the ordered call log and the untouched unit bytes against an independent
model. `--mutation-check` plants eight defects in the model
(`the_current_byte_is_never_examined`, `the_gate_allows_the_last_frame`,
`the_fields_are_swapped`, `the_shift_is_dropped`, `the_gate_is_off_by_one`,
`the_loop_stops_after_the_first_query`, `the_zero_answer_is_returned`,
`the_sequence_query_is_ignored`). Verified 2026-12-27: 300 cases at the
default count, and `--mutation-check` at the default count and at
`--count 1` on seeds 777 and 4242, every mutant caught by a fixed case. No
MPQs are read.