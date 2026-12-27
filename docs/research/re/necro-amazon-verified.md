# Necromancer and Amazon skill functions checked (SKILLS/SkillNec.cpp, SKILLS/SkillAma.cpp, issue #1271)

Functions d2d had ported that no oracle ran. Each section names its oracle
(`tools/emu`) and test, and says what they don't cover. All addresses are
game.exe 1.14d.

## Curse lengths: FUN_005c37a0

FUN_005c37a0 takes the difficulty in AL and a length in ESI. It asks
FUN_00611d30(difficulty) for the DifficultyLevels record and returns the
length over its +0x1c (AiCurseDivisor; signed, towards zero). A missing record
or a divisor of 0 gives the length as it is. It takes no random number.

d2d divides `auralen` by `curse_divisor` for Confuse, Attract, Dim Vision and
Terror. `tools/emu/necro_curse_length.py` runs the function (FUN_00611d30
hooked with a made-up record) and freezes `tests/necro_curse_length_cases.inc`;
`test_necro_curse_length` casts those four through `Fight::spot` on the three
difficulties and reads the state's end. They agree. Amplify Damage keeps
`auralen` (the choice of divided curses is skills.md "Curse lengths", not run
here).

Not covered: d2d raises a length under 25 frames to 25 and this function
doesn't; no Necromancer curse in 1.14d gets that low (the shortest here is Dim
Vision's 175 / 4 = 43 at level 1 on Hell). The other two places d2d divides
(deaths.cpp's Dim Vision from a death, tick.cpp) aren't run.

## Confuse: FUN_005c3f20, FUN_005c3de0, FUN_005c3d50, FUN_005c3db0

- **FUN_005c3f20** (do 61) returns 0, having done nothing, for a skill id past
  Skills.txt, an `aurastat1` below -1 or past ItemStatCost, or an
  `auratargetstate` below 0 or past States. Else it sets the caster's +0xc4
  bit 0x40 and walks FUN_0056e780 (round the caster's target point, radius
  `aurarange`, filter `aurafilter`) with FUN_005c3de0, handing it the length
  `auralen` / AiCurseDivisor and the five passive stats at +0x56.
- **FUN_005c3d50** takes a unit that is a monster, evil (FUN_006259b0 0), an
  enemy of the caster (FUN_00554200), alive (FUN_005541b0) and one
  FUN_0056e2f0(unit, 0xb) lets swap AI, in that order.
- **FUN_005c3de0** puts the state (FUN_0056e970, end callback FUN_005c3db0);
  only if that succeeds does it set the passive stats, alignment 1, unit list
  9, the think's kind 3 (FUN_00573090) and event 10 at frame + length.
- **FUN_005c3db0**, the state's end: alignment 0 (FUN_005543b0), the state off
  (FUN_00639db0), off the list (FUN_005b1a90).

No seed function is called. d2d (`Fight::spot`) agrees on whom it takes, the
radius, the alignment, the kind, the length and the empty seed draws:
`tools/emu/necro_confuse.py` runs the four functions and freezes
`tests/necro_confuse_cases.inc`; `test_necro_confuse` casts the same kinds of
monster at three skill levels and difficulties, on the radius and a subtile
past it.

Not covered: the walk's rooms and aurafilter (`area_walk.py`,
`aura_filter.py` run those); d2d's walk takes only targetable monsters, which
filter 2 doesn't ask for; the state's end and curse resistance; the passive
stats (none on Confuse's row).

## Attract: FUN_005c3b90 (0x5c3bcc), FUN_005c3b30, FUN_005c3b00

- **FUN_005c3b90** (do 59) reads the unit cast at (FUN_00553540) and returns
  0 unless FUN_005c31f0 takes it and the row's `aurastat1` and
  `auratargetstate` are in range. FUN_005c31f0, in order: evil (FUN_006259b0
  0), FUN_0056e2f0(unit, 0x13), alive, its room out of town, an enemy of the
  caster. Then the **caster's** +0xc4 |= 0x40, the target's alignment 1, unit
  list 9, FUN_0056e580, the walk FUN_0056e780 (round the caster's target,
  radius `aurarange`, filter `aurafilter`) with FUN_005c3b30, and the state for
  `auralen` / AiCurseDivisor with end callback FUN_005c3b00.
- **FUN_005c3b30** asks **FUN_005c31f0 again** of each unit walked. One it
  takes gets the think's kind 2 (1 for a player cast at) with the target's id
  (FUN_00573090) and event 10 at the state's end.
- **FUN_005c3b00**, the state's end: alignment 0, the state off, off the list.

No seed function is called. `tools/emu/necro_attract.py` runs the three and
freezes `tests/necro_attract_cases.inc`; `test_necro_attract` compares
`Fight::spot` at three levels and difficulties.

**Difference (not fixed: strike.cpp is another open PR's).** d2d's walk asks a
monster only for alignment 0 and MonStats `switchai` (the `set` lambda), not
FUN_005c31f0. So a champion, unique, superunique, Possessed or
uninterruptable monster within `aurarange` of an Attracted one goes for it in
d2d and not in game.exe. The change, in `Fight::spot`'s `kAttract` branch:

```cpp
within(lure.unit.x, lure.unit.y, calc(skill, skill.aurarange, lvl), [&](std::size_t index) {
    auto& other = monsters[index];
    if (!other.align && other.alive() && swaps_ai(*game_data, other)) set(other, 2, lure.id);
});
```

The test leaves those walked kinds out. Also not covered: the walk's rooms and
aurafilter, a hostile player cast at (kind 1), the state's end.
