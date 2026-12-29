# SOURCE: unload monster store — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited`: `005431f0`
(510 bytes), no source column, one caller and fourteen callees; refs net-host.md:150
and :261 ("Is FUN_005431f0 really the unit proxy store?"), collision.md:5299 (as a
caller of the inactive-unit record store), drlg.md:1601 ("Monsters are stored
(FUN_005431f0)") and inactive-unit-remove.md:12. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x5431f0 0x5433ee /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005431f0` | `unload_monster_store` | The store an unloaded room's monsters go through: the unit in ESI (its one caller carries it down), one stack word, the game pointer, `RET 0x4`. It asks the dead test about the unit and computes a save flag through a chain of gates — level check, hidden/dead state, alignment, a monster data bit, the AI-flag bit 31 with its owner lookup and the pet-release check — ending at MonStats2 `restore`: 0 or no row clears the flag, 2 sets it, 1 keeps it; a nonzero pet-check answer diverts to the flag-word exit (OR `unit+0xc8` with 0x100, optional save through inactive_unit_save, path free), otherwise the removal exit. `tools/emu/unload_monster_store.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md).

In plain words, with what comes back: [inactive-monsters.md](inactive-monsters.md).

## Reading

`XrefsTo 0x5431f0` lists one call site, `0x543418`, in `FUN_005433f0`, the store
dispatcher of drlg.md:1601; that in turn is called from
`d2d_gamedata_sweep_idle_rooms` (`0x52d2a9`) for each unit of an idle room past
ten sweeps. The sweep carries the unit in EDX and ESI alike, so the store sees
its unit in ESI without a formal argument; ECX and EDX at entry are dead words.

The prologue saves EBX/EDI/ESI and hands its one stack word straight to
`unit_room` (`0x620bb0`, the unit's path answer) before anything else — that is
also the level-id input of `0x61a1b0` a few instructions later. The dead test
`0x5541b0` sets the dead flag; then two arms each force the save-flag word on:
the level-check answer `0x642820(level id)` and bit 25 of `unit+0xc4`. A subid
word of 0xC at `unit+0x10` (a corpse) steps the room's seed at +0x6c (or at
addresses 0 and 4 when there's no room), so a corpse is kept 1 time in 3: multiply by `0x6ac690c5`, add, store
back with the carry folded into the high word, multiply the sum by `0xaaaaaaab`,
and keep the flag only while the low result equals `(product >> 32 >> 1) * 3` —
otherwise it clears to 0 (restoring the forced word when it keeps).

A dead unit then asks the hidden/dead state `0x63a770` (nonzero clears) and the
alignment `0x6259b0` (an answer of 2 clears). Units with `unit+0xd0` below 8 take
one more turn: a dead one clears, an alive one sets the flag to 1 and runs the
pair `0x5543b0(unit, 0, 1)` plus `0x5b1a90(game, unit)`, whose answer nothing
reads. The monster data bit `0x5a0180(unit, 0x18)` clears a dead unit's flag. Bit
31 of `unit+0xc4` routes through the owner lookup `0x58f0d0`: a null owner or one
whose first word is nonzero clears the flag outright; an owner with a zero first
word goes to the pet check `pet_release_check` (`0x5752b0(game, owner, unit)`),
whose answer is stored and whose flag-clear runs the same. Bit 9 clears too.

MonStats2's `restore` (tables at `0x744304`) then decides: a signed
class outside the limit at +0xa80, a record word (stride 0x1a8, +0x18) outside
the limit at +0xa98 or a null record base clears the flag; `restore` at
+0x130 (stride 0x134 off the base at +0xa90) clears it at 0, sets it at 2 and
leaves it at 1. At the end, a stored nonzero pet-check answer takes exit A — OR
`0x100` into `unit+0xc8`, save through `inactive_unit_save` (`0x542e10`) when
the flag survived, then the path free `0x64c450` — and exits with its answer;
exit B saves under the same condition and removes the unit through `0x555600`.

## The oracle

`tools/emu/unload_monster_store.py` hooks the fourteen callees with scripted
per-case values, presets a unit block (type-class word, subid, the flag words,
the level word), an optional path block with two hash words, an object-type
table behind `0x744304`, owner blocks and a zeroed page at address 0 for the
null-path hash. Thirteen fixed cases cover the base store, both hash outcomes
and the null-path hash, the dead-unit clears (monster bit, hidden state,
alignment 2, dead class, bit 9), the pet exit with its flag word, a nonzero
owner and the table revival; 1000 random cases mix the rest. It checks the call
trace with arguments — registers included — the rewritten hash pair, `unit+0xc8`
after the run, the returned EAX on both exits, the preserved EBX/ESI/EDI and the
ESP the `RET 0x4` leaves.

`--mutation-check` plants ten model defects and requires the machine run to
catch each: the dead test ignored, the level check ignored, the hash keep
forced off, the hidden/dead gate, the alignment gate, the monster bit, the owner
gate, the pet result, the table gate and the flag-word OR.

Run it with `cd tools/emu && .venv/bin/python unload_monster_store.py --exe
/path/to/game.exe [--mutation-check]`.