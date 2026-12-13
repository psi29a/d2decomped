# FUN_00420040 — `slog_cs_init`

Initialises the four SLog critical sections at `0x779238`. `source-storm-init.md`
places it second in `storm_init` (its sole caller, per XrefsTo on 2026-12-13):
after the memory-protection section init and before the power-of-10 table build.

## Shape

No arguments, no writes of its own: one load of the `InitializeCriticalSection`
import word `[0x6cc210]`, then four calls through it with `0x779238 + k * 0x18`
for k = 0..3 (`ADD ESI,0x18` between them, counter in EDI from 4 down). The call
site makes no ESP adjustment, so the callee pops its own word — emu's default stub for
this import answers with a stack delta of 1, the same convention. Nothing reloads
EAX after the loop, so the function returns whatever the last answer was.

The sections are the ones `slog_unlock` (`FUN_0041fce0`, source-frontier.md) later
releases through `LeaveCriticalSection(0x779238 + index * 0x18)`; `SLog` callers
pass that index back after a record lookup.

## The oracle

`tools/emu/slog_cs_init.py` runs the function against game.exe 1.14d with the
import word's stub logging each call (slot name, pointer, return address at
entry) and answering with a per-case value; the observable is that log plus the
returned EAX, and a sentinel check that the window around `0x779238` stays clean.
Six model mutants (`loop_count_off_by_one`, `section_step_wrong`,
`table_base_shifted`, `import_word_swapped`, `advance_before_call`,
`final_answer_dropped`); the first fixed case catches each of them, so a
single-case run covers the set.

Trace date: 2026-12-13.