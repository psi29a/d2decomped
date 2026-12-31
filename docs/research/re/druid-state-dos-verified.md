# The Druid's state dos, run in game.exe

`tools/emu/druid_state_dos.py` runs do 116 and 120 in
game.exe 1.14d; `tests/test_druid_state_dos.cpp` replays its cases through
d2d's `Fight`. Its docstring says what is hooked.

| Function | What game.exe does | d2d |
|---|---|---|
| `FUN_005c6ec0` with `FUN_0056c740` (do 116: Werewolf, Werebear) | Takes off every state of the row's States.txt group, its own too; with one off, starts the delay and returns 0. Else puts the aurastate till frame + `auralen`, its aurastats at the skill's level | Agrees (`shift_back`, `start_state`) |
| `FUN_005c77c0` (do 120: Feral Rage, Maul) | The charges (stat 0xa9) go to the old count + 1, or calc2 when that is less; the state runs `auralen` frames again, its aurastats at the charge count | Agrees on a hit (`frenzy`). The hit itself (`FUN_0057d4f0`, and `FUN_006444a0`'s word that it landed) is hooked |

Not compared: a shift on a row with group 0 whose own state is already on does
nothing in game.exe, while d2d's `start_state` renews it (wolf and bear are
group 3).
