# The party DC6 teardown (`FUN_0049c0f0`) — game.exe 1.14d

`FUN_0049c0f0()` — no arguments, plain `RET` — frees the five party-panel DC6
cel pointers. `party_ui_dc6_load` (`FUN_0049c0a0`) stores them: it calls
`ui_dc6_load` for the five Menu\party strings and keeps each result in turn at
DAT_007bf018, 007bf01c, 007bf020, 007bf024 and 007bf028 (party_ui_dc6_load.py:13,
which calls this function "its twin"); the ui_state call-order walk registers
it among the teardown entries after `FUN_00453d90`'s loads (ui_state.py:253),
and its one caller is the teardown `FUN_00453de0` (`XrefsTo 0049c0f0`, measured
2026-12-27). This note records the exact trace and its oracle.

## The function

```
0049c0f0  MOV ECX,[0x007bf018]            ; slot 1's pointer
0049c0f6  PUSH ESI / XOR ESI,ESI
0049c0f9  CMP ECX,ESI / JZ 0x0049c108     ; zero: nothing run for the slot
0049c0fd  CALL 0x00478a00                 ; the cels free (names.tsv: client_cels_free)
0049c102  MOV dword ptr [0x007bf018],ESI  ; the slot is cleared
0049c108  MOV ECX,[0x007bf01c]            ; ... the same five times, ascending
0049c10e..0x0049c156                        (slots at +0x1c, +0x20, +0x24, +0x28)
0049c15c  POP ESI / RET                   ; ESI restored; no answer
```

Each non-zero slot is passed in ECX to `FUN_00478a00` and zeroed; the walk
order is ascending address order. ESI is saved and restored.

## Oracle

`tools/emu/party_ui_dc6_free.py` runs `FUN_0049c0f0` as game.exe wrote it; only
the cels free is hooked, logging what each call carries. Every case plants the
five slots with sentinel pointers or zeros, then compares the ordered free log,
all five slots after the run (each zeroed) and the ESI and stack invariants.
Fixed cases cover five distinct slots, a mix with zeros, first-only, last-only
and all-zero; random cases re-roll them. `--mutation-check` plants six defects
in the model (`the_free_order_is_reversed`, `the_zero_slots_are_freed_too`,
`the_first_slot_is_skipped`, `the_last_slot_is_skipped`,
`the_freed_word_moves`, `the_globals_are_not_cleared`). Verified 2026-12-27:
300 cases at the default count, and `--mutation-check` at the default count and
at `--count 1` on seeds 777 and 4242, every mutant caught by a fixed case. No
MPQs are read.