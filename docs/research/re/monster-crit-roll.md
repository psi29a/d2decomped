# SOURCE: a monster's critical-strike draw — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `005a5560`. Read from
the disassembly (232 bytes, `0x5a5560..0x5a5645`, `RET 0x4`: one stack word the
callee takes) and run by `tools/emu/monster_crit_roll.py` (`--mutation-check`),
which hooks the two callees, plants the fake data block, the two units, the
damage record and the seed per case, and compares the call log, the doubled
words and the end state with a model of the branches. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm
0x5a5560 0x5a5645`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005a5560` | `monster_crit_roll` | Fastcall: ECX the attacker, one stack word its damage record, EDX a skill index, a plain `RET 0x4`, nothing handed back. A null attacker returns at once (`0x5a5564`). The attacker's first dword must be 1 and its `+0x4` class read signed, non-negative and below the row count at `[[DAT_00744304]+0xa80]`; the row is `[[DAT_00744304]+0xa78] + class * 0x1a8`, the MonStats layout units.md:246 and table-row-word-has.md describe, and its byte `+0xa6` is the Crit column (components/txtbin/bin_columns.inc). A zero row or a zero Crit ends the function. The draw steps the attacker's seed `{unit+0x20, unit+0x24}` through the `0x6ac690c5` multiply and adds the old high word, storing both back (`0x5a55b7..0x5a55d8`); the roll is the new low word mod 100 through the `0x51eb851f` divide (`SHR 5`, `IMUL 0x64`, subtracted from the byte, `0x5a55db..0x5a55e4`) and the hit needs it strictly below Crit, since `SUB BL,AL` / `CMP BL,[row+0xa6]` / `JNC` at `0x5a55e6` leaves the carry clear on a tie. A hit doubles six record words in place, `+0x8`, `+0x10`, `+0x1c` and `+0x20` through `+0x28` (`0x5a55f0..0x5a5625`). `0x5a55f9` reloads ESI with the saved EDX argument and `0x5a5628` tests it, so a null skill index leaves the words doubled and skips both calls. With one set, `or_when_nibble_clear` (`FUN_00554650`, names.tsv) runs as a fastcall on the record with 0x10, and a zero answer calls the overlay `FUN_00621e40` (`RET 0xc`) with the skill index, 0x36 and that answer. Three call sites, XrefsTo measured 2026-12-26: `FUN_0056b9c0` at `0x56ba5f`, `FUN_0057b7d0` at `0x57bd7a` and `FUN_005ad730` at `0x5ad884`; combat.md:730 records that a critical-strike or deadly-strike roll landing in `FUN_0057b7d0` raises the record's 0x2000 flag | not compared with d2d yet |

## The row and the seed

The row read matches the one `table_row_word_has` (names.tsv row `005dd2d0`)
walks: the same `DAT_00744304` block, the same base at `+0xa78`, the same count
at `+0xa80` and the same `0x1a8` entry stride. This function differs in what it
reads from the row, a single byte at `+0xa6`, and in what it does with the
answer. The seed words are the unit's `+0x20` / `+0x24`, the LCG act1-end.md
and drops.md describe for the same fields.

Two details a port has to keep. The roll comes from the **new** low word, the
one the step just stored, because `MUL EBX` at `0x5a55d6` leaves the product in
EDX:EAX and the divide runs on that result; the old seed value plays no part in
the comparison. And the comparison is strict: `CMP BL,[row+0xa6]` overwrites the
flags of the earlier `SUB BL,AL`, and the `JNC` after it tests that compare's carry,
so a roll equal to Crit misses.

## What the oracle pins

Twenty-four planted model defects, each caught: the null-attacker test dropped,
the kind test dropped and inverted, the class sign test dropped, the row count
test dropped and inverted, the row stride wrong, the row base wrong, the Crit
byte offset wrong, the Crit test dropped and inverted, the comparison made
inclusive, the LCG's high word dropped, its add dropped, the divide divisor
wrong, the mod off by one, the seed not stored back, one doubled word left
undoubled, each of them tripled, the overlay flag wrong, its stat wrong, the
overlay call dropped, its answer ignored, and the skill-index test dropped.

Fixed cases cover a null attacker, an attacker whose kind is not 1, a negative
class, a class at or past the row count, a row with no Crit, the hit, the roll
equal to Crit, the roll one below it, the roll one above it, Crit at its
maximum, a seed whose high word carries into the new low, an overlay helper
that answers nonzero, a null struck record and a hit with a null skill index.
Forty-six more are random at the default `--count 60`. Each case also pins
`ESP` against the stack the endings leave behind and `EIP` at `emu.RET_MAGIC`.

The boundary cases were measured against the run rather than assumed: with the
seed `{7, 9}` the new low word is `0xeb6df56c`, whose mod 100 is 12, and a Crit
of 12 misses while 13 hits. The six doubled words carry distinct values with
the top bit set, so an undoubled or tripled word cannot pass for a doubled one.