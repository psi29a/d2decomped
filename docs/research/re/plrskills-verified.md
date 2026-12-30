# UNIT/PlrSkills.cpp: the client's state callbacks

The eleven functions of issue #1271 in this module, run by
`tools/emu/plrskills.py` with every callee hooked. States.txt's `setfunc`
(table 0x72a690) runs as a state comes on, `remfunc` (0x72a710) as it goes;
each takes ECX the unit and EDX the state.

| Function | Reached as | game.exe does | d2d |
|---|---|---|---|
| `FUN_004d88a0` | setfunc 3 (blaze) | not on the local player: from the state list's skill (stat 0x15e) and level (0x15f), when the unit's skill level differs, sets the skill's points and its bonus (`FUN_00647280`, `FUN_00647aa0`) so it comes to that level | nothing to call: no client skill list for other units |
| `FUN_004d9090` | setfunc 7 (hurricane) | plays the state skill's prgsound (+0x10e, over 0) on the unit | `ClientSession::state_loops`, the player's own only; read, not run |
| `FUN_004d90f0` | remfunc 4 (hurricane) | the same row: stops that sound if `FUN_004ca900` finds it on the unit | `Audio::stop_owners`; read, not run |
| `FUN_004d9180` | setfunc 10 (redeemed) | a client missile, the state skill's cltmissilea (+0xea), at skill level 1; corpse +0xc4 gets 0x20, +0xc8 0x40000 | `Fight::redeemed_look`: the same missile name |
| `FUN_004d9260` | remfunc 7 (uninterruptable) | a monster whose current skill is 0xa7: zeroes the skill's target and takes collision 0x100 off that spot | `Monster::nesting` (ai.cpp); nothing to call |
| `FUN_004d96b0` | setfunc 17 (restinpeace) | a missile, the state's `missile` (+0x3a), its `skill` or 0, level 1 | `Fight::redeemed_look`: the same missile name |
| `FUN_004d9740` | setfunc 18 (corpseexp) | blood first (`FUN_004af890`, 5), then the same as setfunc 17 | `Fight::reanimate_rise`: the same blood count and missile name |
| `FUN_004d97f0` | as a state with a `colorshift` comes or goes | of the unit's states, the first row with the highest `colorpri` over 0 gives unit +0x6c its shift (row 0 never); the local player's light takes its `light-r/g/b`; shift 104 is left off the local player in video modes over 3 | `dress` (session.hpp): the same shift on stock rows |
| `FUN_004d9920` | from `FUN_004d9b20` | below | `dress`, `rules::state_cast_row` |
| `FUN_004d9b20` | a state comes on | onsound if not already on (else its stat list is refreshed), the state set, the shift, `FUN_004d9920` | `dress`: the sound as the state is first seen; read, not run |
| `FUN_004d9c30` | a state goes | offsound if it was on, the state off, the shift, `removerlay`, overlay1 / 2 removed | `dress` and draw.cpp: the offsound; read, not run |

## A state's castoverlay and loops (FUN_004d9920)

- A `castoverlay` is made as an overlay of kind 4 (9 for an `aura` state)
  that names overlay1 and overlay2. `FUN_00470c30` makes those two (kind 3,
  or 8) on the tick the cast first wraps: after ceil(Frames x 16 / AnimRate)
  ticks. So a curse's hit flash plays before its mark, and a warcry's start
  before its loop.
- An `aura` state on a unit that already has another one (`FUN_0063a250`,
  asked with this state off) gets no cast: its loops start at once.
- A state with `nooverlays` (States +0x14 bit 3) makes none of this; stock
  overlay3 / 4 are only on such rows, whose setfuncs add them.

d2d started the cast and the loops together, and cast on every aura state.
It now waits (`StateClock::Seen::wait`); `tests/test_state_cast.cpp` holds
game.exe's answers. `dress` itself was built, not run: no test reaches it.

## Colour shift

The stock rows with a `colorshift` are the only ones with a `colorpri`, so
d2d's choice (highest `colorpri` among states with a shift) matches: the
oracle runs `FUN_004d97f0` on each set of up to three of the stock rows that
have a `colorpri` or `colorshift`, and three that have neither. A
table with a `colorpri` and no shift, or two shifts at one `colorpri`, would
differ. The light colour is read by the 3D drivers only (lighting.md), and
so is the mode test on shift 104. The oracle's unit is never the local player,
so those two were read, not run.

## Maul's and Feral Rage's charges (FUN_004d9480, setfunc 16)

States.txt rows 117 `maul` and 120 `feralrage` are `nooverlays`, `setfunc` 16.
It reads the state list's stats 169 (0xa9, `skill_frenzy`: the charges), 350
(the skill) and 351 (its level); max is the skill's calc at +0x13c (`calc2`)
and nothing changes when it is under 1. The runs are the Overlay.txt rows
overlay1..overlay2 and overlay3..overlay4 (`maul1`..`maul5`, `maul1back`..).
Max and the charges are held to the first run's length, for both runs. Each
run shows the row at overlay1 + (charges - 1) x its length / max (toward zero),
added as kind 3 if missing, and the run's other rows come off; an index past
the run shows none. `tools/emu/state_charge_overlays_sync.py` runs it and
writes `tests/stacked_overlays_cases.inc` (`rules::stacked_overlay_rows`,
`test_stacked_overlays`).

In d2d the player and the other players carry it in the View (`View::stacks`,
`test_stacked_overlays_view`); a joined game.exe host's players by their 0xa8 /
0xaa state lists. Only a player can have the two states (Skills.txt rows 232
and 233, the Druid's), so no monster, merc or pet does.

## Not covered

- Other players' Hurricane: `state_loops` holds the local player's only,
  where setfunc 7 runs for any unit.
- `FUN_004d9b20` sets only the state on a dead unit for a `notondead` state.
- `removerlay` (delerium only) isn't loaded.
- An overlay's `1ofN` variant (1 on every stock row these read).
- Whether the server resends a state already on, which would cast it again.

states.md "Overlays" still says only that `castoverlay` plays as the state starts
(left for an open pull request's sake): add "overlay1 / 2 start as it ends
(`FUN_004d9920`, plrskills-verified.md)".

Re-check: `python3 tools/ghidra/fn.py 004d9920 00470c30 004d97f0`, and
`.venv/bin/python plrskills.py --mutation-check` in tools/emu with
`D2_MPQ_DIR` set.
