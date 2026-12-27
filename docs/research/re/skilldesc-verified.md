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
corner box (FUN_004ed3f0). `gen --levels 99` adds every button level up to 99.

2026-12-27: 2773 tooltips of 222 skills, none differ (24751 with
`gen --levels 99`). Before the fix above, only the Assassin's Attack did.

The format fixes below show in none of them: the same 24751 tooltips also
match with the `skill_text.hpp` from before those fixes (2026-12-27).

Not covered: English only; a unit with no items, weapon, strength or
dexterity; the tree's and buttons' box layout and font sizes; the font measure
is stubbed. The scroll and tome count search (FUN_004a9a90 ..) runs on a unit
with no inventory. Game text is never committed, so CI doesn't run this.

## The line formats (FUN_004edea0 and SkillDesc.cpp under it)

`tools/emu/skill_desc_lines.py` runs FUN_004edea0 on made-up records, strings
and values, 24 lines a format: zeros, equal pairs, negatives, levels 1, 2, 20
and 25, with and without the row's texts. It runs FUN_004ec090, 004ec140,
004ec220, 004ec280, 004ec2e0, 004ec510, 004ec540, 004ec620, 004ec6f0,
004ec740, 004ec7e0, 004ec900, 004ecc80, 004eccf0, 004ecf50, 004ed150 and
004ed3f0 and the number formatters for real, and checks the unit, skill,
level, missile and flags of each hooked call.
`tests/game/test_skill_desc_lines.cpp` gives `desc_line` the same rows.

Not covered: the hooked leaves (calcs, damage, length, attack rating, the
summon's and missile's numbers have their own oracles or none); level 0, which
no builder asks a line at; formats 44..46, 64, 65, 69, 74 and 75, which no
1.14d row uses and d2d doesn't write; a colour that isn't one digit. Format 40
runs with a %s text only: an empty %s argument ends FUN_005269d0's text there
(0x526b38), d2d's `d2_format` goes on. No 1.14d row has one.

## Format 16's tenths (FUN_004e7650)

With a tenth on either side game.exe prints both with one, "%d.%d-%d.%d":
"10.2-2.0", not "10.2-2". One 1.14d row uses the format; the whole-tooltip
sweep shows no level where it has a tenth.

## The element's damage line (FUN_004ec220: formats 10, 24, 48)

- It returns only when both values are 0 in 256ths, then shows them >> 8:
  damage under 1 prints "0", where d2d left the line out.
- Format 24 passes the row's text a as the label. Unset (0x1506, an empty
  string) it stays unlabelled; d2d put the EType's label there.
- Without a label FUN_004ec140 asks FUN_004e6f60 for the EType's, and writes
  nothing for a skill with no EType; d2d wrote fire's.

The whole-tooltip sweep shows no 1.14d skill that reaches these.

## Formats 50 and 59: the label is the row's text (FUN_004ec280, FUN_004ec140)

Both pass text a to FUN_004ec140 as the label, so an unset one is empty, not
the EType's. Format 59 also prints its line when both calcs are 0; d2d left it
out. No 1.14d row that the sweep asks differs.

## Format 14 without an EType (FUN_004edca0)

It writes the length, then the damage line only when FUN_004e6f60 has a label
for the skill's EType (`004edd3f`); d2d wrote fire's. Every 1.14d format 14
skill has one.

## Formats 41 and 51 with nothing to say

Format 41 counts as written whatever FUN_004ecf50 does (a skill with no summon
writes nothing); format 51 without a text writes a blank line. d2d returned
false and wrote nothing. No 1.14d row is either.
