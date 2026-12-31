# The Druid's state dos, run in game.exe

`tools/emu/druid_state_dos.py` runs do 116, 120, 124 and Rabies' infection in
game.exe 1.14d; `tests/test_druid_state_dos.cpp` replays its cases through
d2d's `Fight`. Its docstring says what is hooked.

| Function | What game.exe does | d2d |
|---|---|---|
| `FUN_005c6ec0` with `FUN_0056c740` (do 116: Werewolf, Werebear) | Takes off every state of the row's States.txt group, its own too; with one off, starts the delay and returns 0. Else puts the aurastate till frame + `auralen`, its aurastats at the skill's level | Agrees (`shift_back`, `start_state`) |
| `FUN_005c77c0` (do 120: Feral Rage, Maul) | The charges (stat 0xa9) go to the old count + 1, or calc2 when that is less; the state runs `auralen` frames again, its aurastats at the charge count | Agrees on a hit (`frenzy`). The hit itself (`FUN_0057d4f0`, and `FUN_006444a0`'s word that it landed) is hooked |
| `FUN_005c7db0`, `FUN_005c7b10`, `FUN_005c7ce0` (Rabies) | Below level 1 nothing. The state till frame + length unless it is on; then rabiesplague with request flags 0x8000, whose +0x4c is the length and `FUN_0059fa30` takes it for the missile's frames | d2d gave the plague the row's Range 10 + LevRange 5 a level, so it stopped spreading long before the state ended. Fixed |
| `FUN_005c8190` (do 124: Armageddon, Hurricane) | Every cast draws rand(0x10000) on the caster's seed (0x5c8225) into the skill record's +0x18; the length is at least 1; the pulse's event is Param4 frames on | d2d drew only for Armageddon, so a Hurricane cast left the seed a step behind; it took a length of 0 for no end. Both fixed |

Not compared: a shift on a row with group 0 whose own state is already on does
nothing in game.exe, while d2d's `start_state` renews it (wolf and bear are
group 3); the plague's data (the caster's type and id), which d2d keeps in its
own form.
