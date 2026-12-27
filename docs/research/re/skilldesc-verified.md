# UI\SkillDesc.cpp: the skill tooltips checked against game.exe

Functions d2d had ported with no oracle (issue #1271), run in tools/emu on
game.exe 1.14d and compared with `components/game/skill_text.hpp`. Each
section names its check and what it does not cover. Background:
[skill-tooltips.md](skill-tooltips.md).

## Attack on the Assassin's button (FUN_004ef990)

After the lines and the level header, skill 0 on a unit of type 0 (a player)
and class 6, the Assassin, appends string 0x5722 before the SkillDesc row's
"str short", with no newline between (`004efaec`..`004efb11`). d2d left it
out. `skill_button_tip` now takes the class.

Checked: `tests/game/test_skill_tip_text.cpp` (made-up rows and strings).

Not covered: the skill bar (`apps/d2d/skills/bar.hpp`) does not pass the class
yet, so the game itself still shows the old line.

## Every skill's tooltip (FUN_004eef00, FUN_004ef410, FUN_004ef990)

`tools/emu/skill_tip_sweep.py` runs game.exe's three builders with the
installed English tables for every skill with a SkillDesc row, and compares
each tooltip, lines and colours, with d2d's. Levels 0, 1, 3, 5, 20, 25 and 60,
current and next, item-granted, maxed and not, with and without points in the
other skills, mastery stats, difficulties 0 and 2; a scroll's and tome's
corner box (FUN_004ed3f0). `--levels 99` adds every button level up to 99.

2026-12-27: 2773 tooltips of 222 skills, none differ (24751 with
`--levels 99`). Before the fix above, only the Assassin's Attack did.

Not covered: English only; a unit with no items, weapon, strength or
dexterity; the tree's and buttons' box layout and font sizes; the font measure
is stubbed. The scroll and tome count search (FUN_004a9a90 ..) runs on a unit
with no inventory. Game text is never committed, so CI doesn't run this.
