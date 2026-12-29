# skill_button_cell_draw — FUN_004a9690, one HUD skill-button cell

One function per row here; tables sorted by address. Verified with tools/emu/skill_button_cell_draw.py.

| address | name | what the disassembly shows |
|---|---|---|
| 0x004a9690 | skill_button_cell_draw | the client's HUD button cell: an icon cel blitted through FUN_004f64b0, a hotkey label on one side, and the bound item skill's charge count under it (skills.md "Icon draw" / "hotkey label"; the sole call site is FUN_00496be0, which skill_buttons_draw FUN_00496cf0 runs per ui-module-frontier.md) |

## Signature and the record

- EDX: a record whose +0 word is used twice — first as a Skills.txt index for the icon chain, then
  re-read at 0x4a97c4 as the type selector (2 or 4 take a charge path, anything else falls to the
  fallback count). A negative id bails at 0x4a96a1 with no call; so do an id outside the Skills
  range and a SkillDesc index that is negative or out of range.
- ECX: saved at entry (0x4a969e), restored after the zero fill (0x4a975e) and written into the
  blitted cell at +0x34, so it survives to the renderer as part of that struct.
- Six stack words (RET 0x18 pops them): p1 the label helper's argument, p2 the fallback count for
  each failure path, p3 the mode source, p4 the icon x (left edge), p5 the icon y (bottom edge),
  p6 the left-label flag.

## The icon chain

Skills rows come from sgptDataTables (0x744304): base +0xb98, count +0xba0, stride 0x23c — the same
layout unit-stat-cardinal-placements.md and srv-hit-24-calc-radius-blast.md pinned. The row's +0x194
word is a SkillDesc.txt index (the chain names.tsv already documents at 0x4a89d0), rows base +0xb8c,
count +0xb94, and the body computes the entry as idx*9<<5 = idx*0x120. The blitted cel byte is the
entry's +7 byte (MOVZX at 0x4a96fb; skills.md ties SkillDesc rows to the icon blit).

## Cursor window and the mode quantisation

FUN_00468730 / FUN_00468740 give the cursor (the reads names.tsv documents under
cursor-in-offset-rect.md). Inside [p4, p4+0x30] x [p5-0x30, p5], signed and inclusive on both edges,
p3 is quantised: 0 stays 0, 1 stays 1, 4 stays 4 (SUB 4 / NEG / SBB EAX,EAX / AND 0xfffffffd /
ADD 4 leaves -3+CF-1 intact for any other value), anything else becomes 1. Outside the window the
raw p3 goes to the renderer.

## The blit, the label, and the count

The frame's 0x48-byte cell record is zero-filled through the FUN_00681ef0 thunk (nstack 0; the
caller adds 0xc, so the stub performs the fill in Python), then gets {cel byte at +0, saved ECX at
+0x34, a zero at +0x40} and is handed to FUN_004f64b0 as (&record, x, y, -1, 5, mode) — the
renderer shuffles six words into its vtable call (0x7c8cc0 table), so the oracle hooks it. The
p6 flag picks the hotkey-label drawer: non-zero runs FUN_004a8ed0 (left), zero runs FUN_004a9300
(right); skills.md 3377-3384 names both and says they walk the 16 hotkey slots bound to this icon.
Each helper takes p1 as its one stack word (ret 4).

The charge count comes from FUN_00463dd0's player: with a null player or no inventory (+0x60 = 0)
the tail draws p2. Type 2 (0x4a9828) reads the wielded item through FUN_0063bef0; type 4
(0x4a97d5) reads it, then both hands through FUN_0063bde0 over slots 4 and 5, and keeps slot 5's
answer when slot 4 equals the wielded one (the other hand), else slot 4's. Either path needs item
FUN_00629bb0(item, 0x2d) truthy, FUN_0062ba80(item) truthy and FUN_006289f0(item) truthy — each
later test skips the calls after it — before FUN_00625480(unit, 0x46, 0) supplies the count. The
tail FUN_004a9260 takes (p4, p5) on the stack (ret 8) with the count in ECX on each path; its
internal TEST/JLE means a non-positive count draws nothing but still runs the formatting.

So Throw's button (skill 2) shows the wielded stack's quantity and Left Hand Throw's (4) the other
hand's: a stack of 1 shows 1, an empty one nothing, at x + 4 and the icon's bottom − 1 in colour 3.
The picker's icons (`FUN_004a9870`) show an item skill's charges alone. d2d: `throw_count`
(components/game/skill_button.hpp); tools/emu/skill_button_count.py runs the hands' reads, the item
tests and `FUN_004a9260` for real over 2,000 cases.

## The colour of the two buttons (FUN_00496cf0, FUN_00496be0)

Each frame, for each hand, `FUN_00496cf0` calls `FUN_00496be0`. A skill whose level is under 1 is
replaced by Attack there and then, so a skill lost with a piece of gear leaves the button at once.
Then the draw colour (the last word to `FUN_004f64b0`), in this order:

1. `FUN_004d9fc0` answers 6 for an aura before it checks anything else: colour 4.
2. Any other answer but 0 is colour 1: the weapon, the mana, a state that forbids the skill
   (`FUN_00647960`), or the client's cast delay (`0x7a04fc` against the frame).
3. In town a skill without InTown (Skills.txt) is colour 1, an aura too.
4. Otherwise 0.

The skill picker (`FUN_004aa3a0`) colours by the same answers, without the town rule.

d2d: `skill_button_colour` (components/game/skill_button.hpp) from `View::hand_status`, drawn by
`SkillBar::hand_colour` (apps/d2d/skills/bar.hpp). An aura's icon goes through
the PL2's text shift 4 (`Scene::act_colours`), the picker's too; for red the picker
goes by the weapon gate alone: the View has the status of the two hands' skills only.
`SkillBar::drop_gone` puts a hand whose skill is at level 0 now back to Attack.
tools/emu/skill_button_state.py runs the functions above over 2,000 pairs of buttons.

## Verification

tools/emu/skill_button_cell_draw.py drives stock game.exe against a pure model over fake structs:
27 cases covering both label sides, each quantised mode and two window edges plus two outside
cases, the four icon-chain guards, the player/inventory gates, the null-item and false-test picks
of both type paths, and the fallback count. The five mutants (label side inverted, raw mode,
fallback-only count, swapped hand pick, swapped render coordinates) are caught at one case and at
the whole list. The function's own EAX at RET is dead — the epilogue only pops.