# The path corner points (`FUN_0067a9f0`) — game.exe 1.14d

`FUN_0067a9f0` takes the path struct in ECX and a node in EAX, and is a plain
`ret`. One xref calls it, measured 2026-12-27: `0x67ace2` in the wrapper
`FUN_0067aaa0`. drlg.md:2376 already describes its contract; this page keeps
the addresses and the oracle.

## The function

```
0067a9f9..0067aa13  ECX = [path+0x30] + 0x9c, the destination area, saved to
                    [EBP-0x10]; ESI = EDX = -2 (the sentinel step), EDI = 0
                    (the count); a null node in EAX answers 0 at once.
0067aa19..0067aa1c  the write cursor starts at EBP-0x14 and grows downward;
                    PUSH EBP; MOV EBP,ESP puts EBP four below the entry ESP.
0067aa20..0067aa2d  each step is guarded by count >= 0x4e (78): the walk stops
                    there. ECX = [node+0x14], the next node; a null next ends
                    the walk.
0067aa2f..0067aa4c  the step is the zero-extended word pair at +8/+0xa of the
                    node minus the same of its successor (MOVZX + SUB); it is
                    skipped when it equals the previous step, the (-2, -2)
                    sentinel included.
0067aa4e..0067aa61  otherwise the node's own packed coordinate dword goes into
                    the block at the cursor, the count rises and the step
                    becomes the previous one.
0067aa6b..0067aa95  a count of (count - 2) unsigned past 0x4b — below 2 or
                    above 77 — answers 0; otherwise FUN_006829c0 copies the
                    block, source = EBP-0x10 - count*4 (the BOTTOM of the
                    block, so the points land root end first) to [path+0x30]
                    +0x9c, and the count is the answer.
```

So the caller gets the polyline's corner points, destination object first,
and a straight or one-point chain answers 0 without touching the buffer.

## Oracle

`tools/emu/path_corner_points.py` runs `FUN_0067a9f0` as game.exe wrote it
with the path struct, an object holding a sentinel-filled destination area
and a node chain planted in guest memory; the block copy is hooked as a black
box that performs the copy and logs its three words. Each case diffs the
ordered log and EAX against an independent model and reads the destination
area back — the expected source address comes from the frame layout, so a
wrong block end is caught too. Fixed cases cover the empty chain, one kept
point (the answer stays 0), the sentinel swallowing a (-2, -2) first step, a
two-point bend copied root end first, equal x steps with different y, a high
word only a signed reading turns into an equal step, a repeated tile whose
zero step the sentinel keeps, and 79- and 100-node zigzags that stop past the
range and at the 78-point guard. `--mutation-check` plants eight defects in
the model (`the_step_compare_uses_only_x`, `the_coordinates_are_read_signed`,
`the_previous_step_starts_at_zero`, `the_first_step_is_always_kept`,
`the_final_range_check_takes_seventy_eight`, `the_low_end_of_the_range_is_wrong`,
`the_copy_order_is_kept`, `the_saved_point_is_the_next_node`).
Verified 2026-12-27: 300 cases at the default count, and `--mutation-check`
at the default count and at `--count 1` on seeds 777 and 4242, every mutant
caught by a fixed case. No MPQs are read.