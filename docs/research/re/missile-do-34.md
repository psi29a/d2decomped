# Missile do 34 (Baal Taunt's control): which frames it lays and hits on

Server `FUN_005b04a0` (do 34) and client `FUN_004d6130` (do 56), Missiles.txt
row 546. Read in game.exe 1.14d and run whole by `tools/emu/missile_do_34.py`.

## The rule, the same on both sides

- The ways are counted first: SubMissile1..3 (`+0x18`; the client's
  `+0x1e`) with Param2..4 (`+0x3c`; the client's `+0x5c`), stopping at the
  first row below 0 or delay below 1. None: the missile ends.
- Frames passed is `FUN_0064a3b0`: Range (missile data `+0xe`) less the
  frames left (`+0x10`). Both are Range when it's made (`FUN_0064a2b0`,
  `FUN_0064a330`), and the frames left drop after the do, in the step
  (`FUN_005ae1f0`, `FUN_004d30c0`). So **the first run has 0 passed**.
- Passed below Param1 (`+0x38`; the client's `+0x58`): only the step.
- Otherwise the seed is set to {subtile x, 666} (`0x5b0561`), the pick is
  rand(ways), and passed % that way's delay == 0 lays its row.

Row 546 (25, 3, 45, Range 75) lays row 654 with 27, 30 .. 72 passed at an
even subtile x, and row 655 once, with 45 passed, at an odd one.

## A submissile hits as it's laid

The one just made goes straight to its hit with no unit: server
`FUN_005adf10` (0, 1) at `0x5b0620`, client `FUN_004d2d70` (0, 1) at
`0x4d6298`. So row 654's hit 58 (client 62) and 655's hit 59 (client 63)
send their bolts (547, 549) in the frame it's laid.

- Server: the answer is dropped and the submissile stays. Its Range is 1, so
  its own first run, the frame after, hits a second time (do 3's step
  `FUN_005ae1f0`). Both hits seed on {subtile x, 666}, so the second sends
  the same bolts the same ways: **two sets a lay, a frame apart**.
- Client: `FUN_004d2d70` frees it (`FUN_00465ee0`): one set, at once.

## The first run

- Server: a missile's event is untimed and goes to the head of its class's
  list (`FUN_0059f8a0`, `FUN_005415e0`). The frame walks the missiles before
  the monsters (`FUN_005414d0`: 2, 0, 1, 3, 4), so one a monster makes in
  frame F first runs in F + 1 and lays in F + 1 + passed.
- Client: `FUN_00465aa0` also walks its missiles before its monsters. One
  made before that walk first runs in the same client frame; one made in a
  monster's own update, in the next. Baal Taunt's client copy comes from
  cltstfunc 46 (`FUN_004f0160`, through `FUN_004c5470`), so at the cast's
  start and not its do; row 284 has no cltdofunc. Which of the two cases
  that start is hasn't been traced.

## In d2d

`missiles_update` (missile_flight.hpp) divides `age`, the ticks since the
missile was born, which is right. A monster's missile is pushed into the list by
`monster_update`, and the same tick's `missiles_update` runs it, at age 0.
Age is then the frames passed on every run, and the count isn't off by one.
A player's missile joins at the end of its tick (`Fight::join_pending`) and
first runs at age 1, which is why `Fight::missile_tick`'s dos subtract one.
No player's skill makes a do-34 row.

Against the clock, a monster's missile here runs one tick sooner after its
cast than the server's (F, not F + 1). That's the order of `Fight::world`,
the same for every missile a monster makes, and nothing in do 34.

The hits were wrong: a submissile hit only as its Range ended, one set of
bolts a frame late, half of game.exe's. `hit_as_laid` now hits as it's
laid. The second set is the server's alone, so it's `unseen`.

Not checked: with no way at all and Param1 above 0 (no shipped row),
game.exe ends the missile on its first run and d2d waits till Param1; a
third way (SubMissile3) is not ported, no shipped do-34 row has one.

Re-check: `tools/emu/missile_do_34.py --mutation-check` (2026-12-27: 400
lives a side, 2154 submissiles, 25368
bolts on the server and 12684 on the client; the count a frame either way
and no hit at once are caught) and
`tests/game/test_missile_do_34.cpp` (the same lives, and a monster's cast
through `Fight::world`).
