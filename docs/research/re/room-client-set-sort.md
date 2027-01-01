# The room's client set sort (`FUN_0061a5a0`) — game.exe 1.14d

`FUN_0061a5a0` takes no stack words and is a plain `ret`; the room rides in
EAX, as both callers leave it: `0x61a6f5` in `FUN_0061a660` (the add) and
`0x61a781` in `FUN_0061a700` (the removal), measured 2026-12-27. It is the
"sorted pointer set (+0x48 / +0x78)" step drlg.md:1910 describes and
net-join.md:1252 lists as "a room's client pointer array checked and
bubble-sorted".

## The function

```
0061a5a2..0061a5ae  ESI = EAX (the room); EDX = ESI; CALL FUN_0061a550 — the
                    null scan of drlg.md:1936 answers 1, or dies on a zero
                    entry with line 0x453. A zero answer is fatal here too,
                    with line 0x45b — the same triple (message FUN_00408090,
                    internal error FUN_00408a60 with 0x6cc837, exit -1 through
                    FUN_00681e09); no emulated case reaches it because the real
                    scan answers 1 or halts.
0061a5cf..0061a5d7  EDI = [room+0x78] (the count) - 1, as a SIGNED compare: a
                    count of 0 or 1 skips the passes and runs the last check.
0061a5e0..0061a629  bubble passes bounded n-1 .. 1: each pass walks i from 0 to
                    bound-1 comparing arr[i] with arr[i+1] unsigned (CMP/JBE at
                    0061a5f6..0061a5fd) and swapping when the pair is inverted;
                    a pass without a swap RETURNS at once (0061a620 JZ to the
                    pops) with EAX left at &arr[bound-1] (the LEA at 0061a5fa);
                    a bound that reaches zero falls through to the last check.
0061a62b..0061a649  the last check: every one of the count entries must be
                    nonzero — a zero is fatal with line 0x453 (the shared tail
                    at 0061a5b5); a clean finish returns with EAX = the count.
```

So the set stays ascending and unsigned, the callers' invariants hold after
every add or removal, and both error lines distinguish "the scan said no"
(0x45b) from "a null entry" (0x453).

## Oracle

`tools/emu/room_client_set_sort.py` runs `FUN_0061a5a0` as game.exe wrote it
with the room, its array and a count planted in guest memory; the scan and
the three error calls are hooked as scripted black boxes and logged. Because
the sort writes the planted array, every run re-plants its entries first.
Each case diffs the ordered log, the final array, EAX and ESP against an
independent model; the fatal cases stop the run at the exit hook. Fixed cases
cover a zero count, one entry, an inversion that bubbles a zero into the last
check (line 0x453), equal entries returning at once, a zero scan answer
(line 0x45b), a full sort through the exhausted bound, a high word that only
an unsigned compare leaves alone, three entries sorting in two passes, and an
exact-bound case whose reads stop before the zero pad behind the array.
`--mutation-check` plants eight defects in the model (`the_signed_compare_is_used`,
`the_pass_bound_is_one_more`, `the_swap_flag_persists_across_passes`,
`the_final_verify_is_skipped`, `the_zero_scan_answer_falls_through`,
`the_swapped_pair_is_not_written`, `the_sort_is_descending`,
`the_verify_reads_one_entry_past_the_end`).
Verified 2026-12-27: 300 cases at the default count, and `--mutation-check`
at the default count and at `--count 1` on seeds 777 and 4242, every mutant
caught by a fixed case. No MPQs are read.