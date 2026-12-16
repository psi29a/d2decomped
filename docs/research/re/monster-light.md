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

lighting.md lists this call site among `FUN_00474160`'s type-0 light callers,
next to the player's. d2d's light radius comes from the monster's stats and
its gear (`components/game/fight/`), and the port's boxes do not carry the
Den's special case; the trace did not settle a difference in play, since a
Den monster's MonStats2 radius already covers the ordinary path.
