# The record room resolve (`FUN_00553720`) — game.exe 1.14d

`FUN_00553720(ECX game, EDX record)` is a void helper from SUnit.cpp with
five callers, measured 2026-12-27: `0x535496` in `FUN_00535430`, `0x584973`
in `FUN_00584870`, `0x5855e7` in `FUN_00585580`, `0x5be370` in `FUN_005be290`
and `0x572099` in `FUN_00571f90`. It resolves the record's room and then an
object through the game.

## The function

```
00553729  EDI = record; saved to [EBP-8], game to [EBP-4]
0055372d..0055374f  a null record is fatal: the message for id 0x78a comes
                    from FUN_00408090, goes with 0x6cc837 to the internal
                    error FUN_00408a60 (never returns) and the process exits
                    with -1 through FUN_00681e09; the caller pops both pairs
00553754..0055375c  X = record[+0x14]; the byte at X + 4 goes (pushed) to
                    FUN_006427f0; only the answer's LOW BYTE is kept (ESI)
00553767..00553770  x = X[+0x18], y = X[+0x1c]; EAX = game[0xbc + ESI*4],
                    the act's room-list word (the same layout check-dead-
                    monster-at-coords.md documents at [game+0xbc+act*4])
0055377a  CALL 0x00619da0        ; FUN_00619da0(list, x, y): its ret 0xc pops
                                  ;   the three pushes
00553781  answer != 0 -> done with the room work
00553783..00553790  a zero answer sends the SAME list word (re-read from
                    game + 0xbc + ESI*4), x and y to the alternate finder
                    FUN_0061a140, also ret 0xc
0055379d    its answer non-zero -> CALL 0x0052d0f0 with the game in ECX and
                    the answer in EDX (no stack words)
005537a7..005537b9  finally FUN_00552f60 — the (game, type, id) finder of
                    collision.md: ECX the game, EDX = record[+0x94], and the
                    pushed word is record[+0x98]; its ret 4 pops the push
005537c4  RET                     ; plain: the caller pushes nothing here
```

So the act index reaches the room-list lookup already masked to a byte, the
two finders always receive identical words, and the final resolve runs on
every non-null record whatever the finders answered.

## Oracle

`tools/emu/record_room_resolve.py` runs `FUN_00553720` as game.exe wrote it
with all eight helpers hooked as scripted black boxes and every call logged
with its arguments — the error id, the fatal pair, the exit code, the act
query's input byte, both finders' three words, the follow-up's registers and
the final resolve's type and pushed id. The game buffer carries 257 distinct
per-act words so a lost mask reads another word; fixed cases cover a first-hit
skip, a miss then alternate hit with a high-bit act answer (0x104), both
missing, and the null record whose run stops at the exit hook; random cases
re-roll them. `--mutation-check` plants eight defects in the model
(`the_null_check_is_dropped`, `the_exit_code_is_not_minus_one`,
`the_act_index_keeps_the_high_byte`, `the_x_and_y_are_swapped`,
`the_first_answer_is_ignored`, `the_follow_up_drops_the_game`,
`the_final_lookup_words_are_swapped`, `the_final_lookup_is_skipped`).
Verified 2026-12-27: 300 cases at the default count, and `--mutation-check`
at the default count and at `--count 1` on seeds 777 and 4242, every mutant
caught by a fixed case. No MPQs are read.