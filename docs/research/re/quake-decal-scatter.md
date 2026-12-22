# Quake-decal scatter — FUN_004cea00

`game.exe` 1.14d, `0x4cea00..0x4cecaf` (687 bytes, Ghidra `Disasm`, read on
2026-12-21; the three exits are `RET 0x8`). SHA-256 of the exe:
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`. Oracle:
`tools/emu/quake_decal_scatter.py`.

```sh
cd tools/emu && .venv/bin/python quake_decal_scatter.py --exe /path/to/game.exe --mutation-check
```

One caller (XrefsTo, 2026-12-21): `FUN_004cecc0` (`quake_decal_forward`,
[quake-decal-forward.md](quake-decal-forward.md)), which forwards its unit and
missile with a Missiles.txt row id and a magnitude — `6` for the `[0xc9, 0xe1)`
age range, `0x14` otherwise. collision.md:2543 leaves this body untraced; this
note records what the oracle pins down.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004cea00` | `quake_decal_scatter` | fastcall + two stack words, `ret 0x8`: ECX the unit (stored to the spawned block's `+0x4`), EDX the missile, `[ebp+0x8]` a Missiles.txt row id, `[ebp+0xc]` a magnitude. A negative row exits; the table at `DAT_00744304` gates on the count at `+0xb6c` and a zero row pointer at `+0xb64 + row*0x1a4`; then `unit_room` (FUN_00620bb0). The record's `+0x1e` signed short bounds a random advance through `seed_rand_below` on the missile's own seed (`FUN_0045c3e0`, real); an out-of-range draw exits. A 0x5c-byte block is memset (FUN_00681ef0) with `[0] = 1`, `+0x4` the unit, `+0x10` the selected row, and the missile's skill/level via FUN_0064a280/FUN_0064a210 at `+0x2c`/`+0x30`. Up to four trials draw two inline jitters of `2*mag+1` on the same seed (`jitter = answer - mag`, unsigned circle test against `mag*mag`), take a point from the missile's `+0x2c` block — a data block for types 2/4/5, a path through FUN_006488c0/FUN_00648900 otherwise, a null pointer reading 0 on the path side — test the cell (FUN_00463740) and `unit_blocked_at` (FUN_0064d910), then spawn through FUN_004cd540; a success runs motion_new (FUN_004da000) and the position/velocity setters (FUN_004da1d0/FUN_004da200) with the record's `+0x58`/`+0x5c`, doubled velocity negated for magnitude 6. | no counterpart found in the tree |

## What it does

The body is a gate chain followed by one randomised spawn attempt loop:

- The row id and the count at `DAT_00744304+0xb6c` are compared; a negative row
  or `row >= count` exits. A zero pointer around the chosen record also exits —
  the memory around the row array is zeroed there, so out-of-range reads answer 0.
- `unit_room(missile)` gates on its answer.
- The record's `+0x1e` word is read signed; when the row sits below that bound the
  row advances by a draw on the missile's own seed pair at `+0x20`/`+0x24`, and a
  drawn index outside `[0, count)` exits. This is why the block records both the
  original row id and the selected one.
- Block setup reads the missile's skill and level through the two getters of the
  item-system family and memsets the local first, so the unrecorded fields stay 0.
- Each of up to four trials: two inline draws (each `n = 2*mag+1`; a signed `n`
  under 1 answers 0 without stepping the seed; otherwise one step
  `low*0x6AC690C5 + high`, masked with `n-1` when `(2m)&(2m+1)` is zero — only
  `m == 0` reaches that branch — else reduced by `n`) form a jitter around the
  magnitude; the squared distance must stay `<= mag*mag` in unsigned arithmetic.
  A cell test then a blocked test gate the spawn of the block built above; on a
  successful spawn the motion is positioned and given velocity from the selected
  row's words, doubled (velocity negated) when the magnitude is 6.

The seed state after the run is observable: each draw steps the missile's own
pair in memory. Exits before the row draw leave it untouched; the
`drawn_row_out_of_range` exit advances it once during row selection and then
stops before the trial loop.

## The oracle

`tools/emu/quake_decal_scatter.py --exe game.exe [--count N] [--seed S]
[--mutation-check]`. The rig keeps a Missiles.txt table block at 0x744304 with
its row base and count, a row array whose `+0x1e`, `+0x58` and `+0x5c` words are
scripted per case, zeroed blocks around the array so out-of-range reads answer 0,
one unit value and one missile block with a scripted type, seed pair and source
pointer. The `unit_room`, cell lookup, both path getters, both skill/level
getters, the blocked test, the spawn, motion_new and the two motion setters are
hooked; each records its arguments and answers a scripted sequence that repeats
its last word. The row-randomisation draw runs game.exe's own `seed_rand_below`;
the inlined trial draws run against the real memory seed, so the seed after the
run is compared too.

Each case calls the real function with the row and magnitude on the stack, ECX
and EDX set, then compares the recorded call list (event names plus arguments —
spawn carries the whole 0x5c block), the seed pair read back from the missile,
ESP (entry + 4 + 8) and the return into the magic address.

Sixteen fixed cases cover the gate chain and the loop: a plain type-3 spawn; the
magnitude-6 doubling of speed and negated velocity; the `m == 0` masked draw; a
negative magnitude that answers no draws; a huge magnitude whose squares wrap so
each trial fails the circle test; rows below the floor, past the count and equal
to their bound; a randomised advance onto another row; a drawn index out of range;
a blocked first trial followed by a free one; a null cell skipping to the next
trial; three failed spawns before a success (the fourth-trial cap); a direct-type
missile reading its data block; a null source pointer on the path side; and the
`unit_room` gate answering 0. A seeded sweep fills the remaining cases up to
`--count` (default 96) with random rows, magnitudes, types, seeds and answer
sequences.

Twelve mutants are claimed, one planted in the model per run: `negative_row_runs`
(a negative row still runs the body), `bound_off_by_one` (the row equal to its
bound still randomises), `post_draw_bounds_dropped` (a drawn index past the count
is not re-checked), `trial_cap_shortened` (three trials instead of four),
`circle_check_strict` (`>=` instead of `>` in the circle test),
`jitter_centre_dropped` (the jitter keeps its raw draw, no `-mag`),
`cell_zero_not_fatal` (a null cell does not skip the trial), `blocked_ignored`
(a blocked point still spawns), `spawn_result_ignored` (a zero spawn answer still
builds motion), `magnitude_scaling_dropped` (no doubling at magnitude 6),
`vel_sign_dropped` (velocity keeps its sign) and `row_index_stale` (the block
records the original row id, not the selected one). `--mutation-check` prints the
case that catches each one; the twelve are caught.