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
