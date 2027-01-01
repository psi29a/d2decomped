# A monster's light (`FUN_004ae210`)

`FUN_004ae210` (0x4ae210..0x4ae315, 261 bytes) takes a unit in ECX and gives
it a light: the radius, three colour bytes and a new light object at the
unit's `+0x64`. It runs from four call sites, each passing the unit in ECX —
`FUN_004ae8d0` (0x4aeb82) after a monster's mode and flag change,
`FUN_004aff60` (0x4affaf), `FUN_00478bb0` (0x478c75) and `FUN_004aedd0`
(0x4af058). It has no assert path of its own; a unit that fails a guard
simply leaves the unit alone.

## The reading

| Address | What |
|---|---|
| `FUN_004ae210` | `monster_light_apply`: ECX unit. Four guards: not null, type word `+0` = 1 (a monster), class id `+4` signed in `[0, [+0xa80])`, and the MonStats row (`[+0xa78] + id * 0x1a8`) not null (`PTR_DAT_00744304`, compcode.md). The MonStats2 row comes from `FUN_00451fe0` with the same id; a null row stops here. The radius starts as the larger of MonStats2 `+0x11e` and the gear light (`FUN_0063ebd0`, only its AL: `CMP AL,CL` keeps AL when it is not below CL). In the Den of Evil (level id 8 from `unit_room` → `room_level_id`) the quest state byte `FUN_004b92e0(0, 1)` opens a special case: with unit flag 0x200000 clear (`unit_flags_c4_any`) and the MonStats row's `+0x4c` byte neither 1 nor 2, the radius is 3 whatever the gear gave. A radius of 0 on the ordinary path stops before any store. Otherwise `FUN_00474160(unit, mode 0, radius, 0xff, +0x11f, +0x120, +0x121)` builds the light, the old one at `+0x64` is freed (`unit_free_lightmap`) when set, the new pointer goes there and `unit_set_light_radius` sets `+0x68`. `tools/emu/monster_light_apply.py --mutation-check` |

The Den case is the only one that ignores a zero gear light: a monster whose
MonStats2 radius is 0 and whose gear gives nothing still lights at 3 there,
while the same monster elsewhere gets no light.

`FUN_004b92e0(0, 1)` reads byte 1 of the 37 state bytes S→C 0x5e keeps at
`0x7c0ea4` (cursor-units.md, net-packets.md); its first argument is unused
and the second is bounds-checked below 0x25 (fatal 0x65). Unit flag 0x200000
puts a unit in the client's own hash table (units.md), so the special case
applies to the units the server sent.

lighting.md lists this call site among `FUN_00474160`'s type-0 light callers
(`XOR EDX,EDX` at 0x4ae2ea), next to the player's, so walls shade it at light quality 2 and up (lighting.md). The guards ask for a monster unit
and nothing of its side: a merc, a summon and a revived monster are lit as well. d2d: `rules::monster_light` (components/rules/world/light.cpp),
the Den's 3 included. `FUN_004ad020` runs after it and, for a champion, a unique or
a superunique (monster data `+0x16` & 8), its fixed mod 3 (`FUN_004acc70`) puts a
light of 7 in its place: the row's colour, or a champion's from three draws. The gear light
(`FUN_0063ebd0`: the most lightradius of its pieces' items) is `gear_light` (apps/d2d/session/view.cpp): of the stock
rows, the Fallen's torch (6) and two slingers' potions (1).

A started skill's cltmissile lights its caster too (`FUN_004c5680`, from 1 up to the row's Light) till its do
(`FUN_004c6680`): `Fight::cast_light`. The radius and colour are checked by `tools/emu/cast_light.py`
(every Light byte; 18 and up is 18, FUN_00474290) and test_cast_light; the frames of the growth aren't. A player's next command puts it out too (`FUN_00461250`, 0x461260); a monster unit's
(`FUN_004aff60`) doesn't, so one cut short stays lit through its plain actions till its next skill's do or lit start.
