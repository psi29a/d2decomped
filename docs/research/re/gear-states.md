# The gear's states (stat 98)

A full set can put a States.txt state on its wearer. In 1.14d's Sets.txt six
full bonuses have a `state` mod: Aldur's Watchtower, Immortal King, Tal
Rasha's Wrappings, Griswold's Legacy and M'avina's Battle Hymn name
`fullsetgeneric` (row 175: overlay1 `aura_fanatic`, no group), Trang-Oul's
Avatar names `monsterset` (row 176: group 3, `disguise`, gfxtype 1, gfxclass
135, castoverlay `fire_cast_2`; neither `restrict` nor `meleeonly`). Neither
row has `plrstaydeath`. No other 1.14d table uses the property.

**The param.** `FUN_006336a0` (ECX the text, EDX the record, the offset on the
stack) reads a mod's param as the tables load: a digit or `-` first is a
number; else the row of a Skills name (link `0x96c7cc`), then of a MonType one
(`0x96c868`), then of a States one (`0x96bcf0`), 0 when none has it. d2d:
`rules::apply_mod` with `Tables::skill_id`, then `Tables::param_row` (MonType's
names, then States', filled by `load_tables`). `tools/emu/load_sets.py`
compares every set's params, these too.

**The callback.** `FUN_0055b800` (ItemMode.cpp; ECX game, EDX unit, stack list,
key = stat << 16 | layer, old, new), case 0x62 at `0x55bd7e`: the layer is a
States row under the table's count (+0xc4). `FUN_00639df0` asks whether the
unit has the state.

- New sum not 0 and the unit without it: `FUN_0056c740(unit, state, 0)` takes
  the other states of its group off, `FUN_00639db0(unit, state, 1)` sets it,
  `FUN_00639e30(unit, state, 1)` marks it for the clients.
- New sum 0 and the unit with it: `FUN_0056c740(unit, state, 1)` takes its
  whole group off, then cleared and marked the same way.
- Anything else: nothing.

`FUN_0056c740` (ECX unit, EDX state, stack: its own too) does nothing for group
0 (States +0x1e); it clears each held state of the group and frees its list,
and answers whether there was one. So Werewolf on a wearer of the full set is a
shift back (its do 116 calls it with 1): the disguise goes and no wolf comes.

**When.** A player's unit gets the callback as it is made (`FUN_005348c0`,
`0x534914`), a monster's too (`FUN_00573cb0`, `0x573e5a`), before their items
load, so a saved full set shows from the join. `FUN_00663b40` makes the set's
list anew each time a piece's stats go on and frees it as they come off, and
`FUN_0055dbc0` ends with every worn piece off and on (combat.md "A set's bonus
list"): after each item move the state has gone off and on. So a disguise that
an act change took off (`FUN_00646020`) or a skill's shape replaced is back with
the next item moved.

d2d: `Fight::gear_states_worn` (fight/gear_states.cpp, from `Fight::gear_worn`)
sees a list changed or made anew by its item's stamp (`Item::set_stamp`) and
calls `Fight::gear_state_changed`; `Hero::gear_states` holds the rows, the
player's and the merc's. `Fight::gear_aura_states` hands their names to the
View with the gear auras', so the wearer, another player and a LAN game see
them by the channels those have; `Fight::player_disguise` gives the vampire's
modes, walk and swings.

Oracle: `tools/emu/gear_state.py --mutation-check` runs `FUN_0055b800`,
`FUN_0056c740` and `FUN_006336a0`; its `inc` writes the runs
`tests/game/test_gear_states.cpp` checks.

## The gear's auras in a town

skills.md "The gear's auras" has stat 151's callback (`FUN_0055b800`, case
0x97) and its pulse (`FUN_0056fe40`, unit event 9). Neither asks where the
unit stands. The callback is on the unit before its items load (above), so the
load itself arms each item's event and casts an `immediate` row; a merc's items
the same. `FUN_0056f7f0`, the cast, has a town test (`0x56f857..0x56f890`), but
only for a unit with a skill selected (`FUN_00620250`: its skill list's +0x10)
whose flag 1 (`FUN_006446a0`) is off, on a row without `InTown`: a unit just
loaded has none selected, and every 1.14d aura row is `InTown`. A refusal
there clears the selected skill, and the event is armed again all the same.

So in a town an aura is on its holder (`FUN_0056b740` tests no radius, filter
or room) and on nobody else: every friendly aura's `aurafilter` has 0x2000, the town
rooms `FUN_0056b7e0` passes over. d2d: `World::tick_level` runs
`Fight::gear_aura_frame` where no fight runs, on the same clocks the fight goes
on with; `Fight::auras_at` keeps a friendly aura in a town to its caster;
`test_gear_aura_town`, `test_merc_aura`. In a game joined on a game.exe host
the states are the host's to send (S->C 0xa8), so d2d adds none in a town.

Oracle: `tools/emu/gear_aura_town.py --mutation-check` (the callback, event 9
and `FUN_0056f7f0` run into the do function, in towns and out).
