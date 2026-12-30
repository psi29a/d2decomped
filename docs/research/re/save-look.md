# The save's weapon class for a shapeshifted player

Traced against game.exe 1.14d with `python3 tools/ghidra/fn.py` and checked
by `tools/emu/save_look.py` (`FUN_0063e510` run for real, 2000 cases with
shapeshift states; `--mutation-check`). The rest of the save look
(hands, codes, tints, DT and DD) is in `compcode.md` "The COF name" and the
save-look paragraph under "Look bytes".

## What `FUN_0063d930` asks

The crossbow fix-up of the save's look calls `FUN_0064f380(unit, inventory,
&index, -1, 1)`: mode -1 is the unit's own (`FUN_00621190`), the last
argument 1 keeps a transformed mode. When the unit's `+0xc8` bit 3 is set
(`FUN_00625a70` sets it as a disguise state goes on), `FUN_0064f380` runs
`FUN_00645270` first (`.\COMPOSIT\Composit.cpp` line 0x236), which can
replace the unit type, class and mode that `FUN_0064f060` then reads. A
fix-up for a hand item of component 5 or 6 copies RH's item to LH only
when the answer is `xbw `.

## `FUN_00645270`

Walks the data tables' disguise list (`+0x17c`, count `+0x180`: the
States.txt rows with `disguise` set, in row order) and takes the first
state the unit has (`FUN_00639df0`) that is a States row (id below
`+0xc4`) whose gfxtype (`+0x2d`) is 1 or 2 (a state of another gfxtype
doesn't end the walk). d2d's `rules::disguise_look`.

- gfxtype 1 (Werewolf, Werebear): type 1 (monster), class = gfxclass
  (`+0x2e`); a player's mode becomes its monster twin by `FUN_00645190`
  (table `0x6eb348`, then the class's MonStats2 mode bits `+0xf0`, a miss
  stepping A2 / SC to A1, BL to GH, S2..S4 to S1, RN to WL, any other to NU).
- gfxtype 2 (a player's look): type 0, class = gfxclass, a player's mode
  unchanged.

## `FUN_0064f060` for the answer

- type 1: `FUN_00451fe0(class)` (MonStats row `+0x18` is the MonStats2
  id; stride `0x134`) null: `hth `. Else MonStats2's BaseW (`+0x10`)
  unless the mode is 0 or 0xc (MonMode DT, DD) and its flag (`+6` bit 0,
  compositeDeath) is clear: `hth `. It reads no item.
- type 0: the player branch as before (`rules::unit_weapon_class`), with
  the class gfxclass gave; the class only matters to a Barbarian's and an
  Assassin's two-weapon branches, and `tools/emu/weapon_class_resolve.py` finds neither answers `xbw `.

In stock 1.14d data Werewolf and Werebear are gfxtype 1 and their BaseW is
`hth`, so a shapeshifted player's save has no crossbow copy on LH, which
d2d used to put there. A form whose BaseW is `xbw` (none in stock data)
copies it whatever the player holds.

## d2d

`World::save_header` passes the hero's self-cast states to
`GameData::look_of`, which asks `GameData::transformed_look`
(`FUN_00645270`) and takes the monster's BaseW from `mon_npc`
(`tests/game/test_save_look.cpp`). The sprite needs none of it: the draw's
COF name (`FUN_0046e740` -> `FUN_0064fa00`) runs `FUN_00645270` itself, and
`FUN_0064f5b0`'s monster case takes BaseW (`hth` in DT and DD without
compositeDeath), which d2d's `Scene::disguise_anim` draws the form with
(`cof_weapon_class`).
