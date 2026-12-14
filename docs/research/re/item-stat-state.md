# Item stat state apply `FUN_005be7b0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x5be7b0..0x5beab1` with Ghidra headless (`Disasm`) and `objdump -d`, 2026-12-13.
`XrefsTo 0x5be7b0` lists no call site.

```sh
cd tools/emu
.venv/bin/python item_stat_state_apply.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005be7b0` | `item_stat_state_apply` | owner in `ECX`, unit in `EDX`, `RET 0x14` with the skill record as the first stack word: resolves the record with `FUN_006335f0`, evaluates its `+0xb0` calc, then folds up to three item stats into the state named by the record's `+0x98` word, making that state on the spot when the unit does not carry it. The answer is 1 when a stat was written, 0 otherwise | no counterpart found in the tree |

## The caller

The function is reached through the Misc.txt `pSpell` table at `0x741790`, which
[function-ids.md](function-ids.md) lists as 31 rows of two pointers each. Entry 4 holds
a null client pointer and this address, so the server side of pSpell 4 is this handler.
`FUN_005bf240` picks an entry with `[ebp-8] = edi*8 + 0x741790` and calls it at
`0x5bf305..0x5bf31e` with `ECX` = its own `[ebp-4]`, `EDX` = `EBX` and five stack words
pushed in the order `ESI`, `0`, `[ebp+0x10]`, `[ebp+0x14]`, `[ebp+8]`, which is the
`RET 0x14`. [combat.md](combat.md) describes the pSpell 3 and pSpell 5 handlers around
it under "Drinking a potion"; the object in `EDX` is the one whose word 0 and word 1
gate the dispatcher.

## The record and the duration

`0x5be7b9..0x5be7d3` reads the first stack word into `EDI` and pushes `[EDI+4]`, or
`-1` when the word is null, into `FUN_006335f0`. A null record answers 0 straight away
(`0x5be7da..0x5be7e4`). The record pointer is kept at `[EBP-0x14]` because the `hpregen`
branch below overwrites `EBX` with a scaled value and the loop head needs the record
back.

`FUN_00627c20` then runs the calc at `[record+0xb0]` with the unit and the skill record,
and its answer becomes `len` (`0x5be7e7..0x5be800`). The state id is the sign-extended
word at `[record+0x98]`, and two locals start at 0: the state the unit carries and
`left`, the frames already run.

A positive `len` opens the state-id guards. A non-positive id answers 0
(`0x5be80e..0x5be810`), and so does one at or past `[tables+0xc4]`, the state count the
data table at `0x744304` reports (`0x5be812..0x5be81e`). `FUN_006256b0` looks the state
up on the unit; when it comes back the end frame from `FUN_00626090` minus `[owner+0xa8]`
becomes `left` (`0x5be820..0x5be83d`). A unit that does not carry the state leaves
`left` at 0, and a non-positive `len` skips the guards altogether.

## The walk

`0x5be840..0x5be853` sets a counter and a done flag, then runs the body with the counter
from 0 and repeats while it stays below 3. Each pass reads the sign-extended word at
`[record + 2*i + 0x9e]`. A negative id or one at or past `[tables+0xbd4]` leaves the
loop entirely at `0x5bea59`; the row pointer `[tables+0xbcc] + stat*0x144` reaching 0
skips to the next pass instead (`0x5be85d..0x5be886`).

`FUN_00627c20` evaluates the calc at `[record + 4*i + 0xa4]`. The ids `0x1a`
(manarecovery) and `0x4a` (hpregen) shift the value by 8 first (`0x5be89e..0x5be8aa`),
then the row's shift byte at `+0x18` shifts it again, masked to five bits by the
processor (`0x5be8ad..0x5be8b3`). A value of zero or less restores the record pointer
and moves to the next pass (`0x5be8b5..0x5be8ba`).

The id `6` (vitality) sets a local flag, and both `6` and `0x4a` then reach
`0x5be8d3..0x5be8e4`, where `FUN_0044be50` reads the unit's type word: a zero type runs
`FUN_005c6870` on the value, which is the classic-difficulty scale [combat.md](combat.md)
describes for the potion handlers.

## The state fold

A positive `len` takes the fold at `0x5be93f`. The frame count is
`[owner+0xa8] + left + len`. With no state carried yet, `0x5be957..0x5be971` pushes the
class from `FUN_00451f50`, the type from `FUN_0044be50`, the party word at `[owner+0x1c]`
and the constant 2, and calls `FUN_006251f0`; a null answer skips the pass. The state id
goes in through `FUN_006252d0`, the unit is marked with `FUN_00639db0(unit, id, 1)`, and
a non-zero type word sends `FUN_00540e60(owner, unit, 3, 0)` and
`FUN_005417d0(owner, unit, 3, clock+1, 0, 0)`. The state's end routine is set to
`0x56e900` through `FUN_00625ce0` and the state is announced with `FUN_00626e10(unit,
state, 1)` — the same end routine combat.md names for the potion states.

`FUN_006260b0` sets the frame count, `FUN_00625d00` reads the state's current value for
this stat, and the two are combined as `old * left + value`. The first pass reports the
new count to the party with `FUN_005417d0(owner, unit, 0xc, count, 0, 0)`. When
`len + left` is positive, `CDQ`/`IDIV` divides that total by it and
`FUN_00627150` writes the quotient into the state's stat list with layer 0
(`0x5bea1c..0x5bea38`). The done flag is set at `0x5bea3d`.

## The direct write

A non-positive `len` takes the other arm at `0x5be8f5..0x5be93a`. `FUN_00625480` reads
the unit's current value for the stat, and the row's source-stat word at `+0x32` names
the stat the value is capped by when it sits below `[tables+0xbd4]`: a current value plus
the computed value past that cap pulls the value back to the difference
(`0x5be90a..0x5be92e`). `FUN_006272b0` then writes the value onto the unit's stat list
with layer 0, and the done flag is set.

## The tail

`0x5bea59..0x5beaa1` runs only when the vitality flag is set, the unit is non-null and
the unit's word 0 is zero. `FUN_00625480` reads stat `0x160` and `FUN_005805d0` gives the
life fraction, both reduced to a byte; a gap above 4 allocates an effect through
`FUN_00571a10` with the fraction byte in `DL` and writes it back with
`FUN_00627260(unit, 0x160, fraction, 0)`. The function answers the done flag.

## The name

`item_stat_state_apply`: the item record's stats are applied into a state on the unit.
The three stat slots, the one calc pointer per slot (`[record + 4*i + 0xa4]`) and the
duration calc are the item record layout combat.md already documents for the potion
handlers.

## The oracle

`tools/emu/item_stat_state_apply.py` runs game.exe against a Python transcription of the
listing. It hooks the twenty-two callees — `FUN_006335f0`, `FUN_00627c20`,
`FUN_006256b0`, `FUN_00626090`, `FUN_0044be50`, `FUN_00451f50`, `FUN_005c6870`,
`FUN_00625480`, `FUN_006272b0`, `FUN_006251f0`, `FUN_006252d0`, `FUN_00639db0`,
`FUN_00540e60`, `FUN_005417d0`, `FUN_00625ce0`, `FUN_00626e10`, `FUN_006260b0`,
`FUN_00625d00`, `FUN_00627150`, `FUN_005805d0`, `FUN_00571a10` and `FUN_00627260` — and
records the ordered call log with the arguments and the `ECX`/`EDX` each call carried.
The data table is a synthetic block whose pointer the oracle writes at `0x744304`, with
the state count at `+0xc4`, the stat count at `+0xbd4` and the row array at `+0xbcc`;
each row is `0x144` bytes with a shift byte at `+0x18` and a source stat at `+0x32`. The
model reads the same six blocks through the same addresses, so a mutant that reads the
wrong offset or walks the row array with the wrong stride lands on different bytes.
The fixed cases cover the null record, the null skill record, both duration
signs, both state-id guards, a state already running, a state that ends before the
clock, a span that closes on zero, a negative stat, a stat past the bound, a negative
stat bound, a null row array, row shifts including one past five bits, both doubled
stats, the classic scale on and off, the state build and its give-up, the fold, the
clamp and the tail. `--mutation-check` plants its defects one at a time and each one
falls to a fixed case (run 2026-12-14: `tools/emu/item_stat_state_apply.py --exe
game.exe --mutation-check` reported 60 mutants caught; `--count 1` prints the
fixed-case count).