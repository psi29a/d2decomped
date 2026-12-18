# SOURCE: the unit reach check — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `00548ef0`. Three docs
already cite it: net-packets.md:1348 reads the shared location check
`FUN_005496f0` as "`FUN_00548ef0` with the unit in EAX, range 0x32 in EBX and
the packet's x (u16 +1) and y (u16 +3)", player-frontier.md:107 calls it the
reach check of `c2s_use_belt`, and collision.md:1182 describes the same type
split in `FUN_00649400`. names.tsv's `location_check` row (0x5496f0) names it as
the range step that check runs. This row adds the reading from the disassembly
and the oracle run. Read from the disassembly (140 bytes, 0x548ef0..0x548f7b)
and its two callees; run by `tools/emu/unit_reach_check.py`
(`--mutation-check`), which hooks the two position getters, seeds the unit, its
record and a decoy record, and reads the answer, the seven registers, ESP and
the getter calls back after the run. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x548ef0 0x548f7a`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00548ef0` | `unit_reach_check` | EAX the unit, EBX the subtiles range, two stack words (RET 8): x at [EBP+8] and y at [EBP+0xc], each read as a word. The unit's type dword picks where the position comes from — 2, 4 or 5 read the record's dwords at +0xc and +0x10 straight out of `[unit+0x2c]` with no null test, the remaining types call `FUN_006488c0` (`path_get_x`) and `FUN_00648900` (`path_get_y`) on that record, and a null record gives 0 and 0 with no call. The x difference is made a magnitude by a JNS/NEG pair and compared signed with EBX, then the y difference the same way; 1 when a comparison passes the range, else 0. ECX holds the x magnitude only when the x difference is signed-greater than the range; otherwise ECX holds the zero-extended y word, while EDX keeps the x word. | verified: `components/game/world/objects.cpp` (gaps.py, 2026-12-18) |

## The two position getters

`FUN_006488c0` and `FUN_00648900` are names.tsv's `path_get_x` and
`path_get_y`, the pair counter-spot-spawn.md documents for the same record: they
read a word of the path record and the real bodies raise on a null record, so
the oracle scripts them. Each call takes the record as its one stack word and
cleans it, which is why the check's frame stays balanced across the two calls
and across the whole body: the prologue pushes EBP, ESI and EDI and the epilogue
pops EDI and ESI before the comparisons and EBP with the `RET 8`.

## The callers

XrefsTo on 2026-12-15 lists twelve call sites in ten functions: `FUN_00548f80` (three, inside
the click range step names.tsv's `click_check` row describes), `FUN_00549570`,
`d2d_location_check` (0x5496f0, `location_check`), `FUN_0054b1e0`,
`FUN_0054b560`, `FUN_0054b930`, `FUN_0054bf60`, `FUN_0054c520`,
`d2d_c2s_check_book` (0x549350, `c2s_check_book`) and `FUN_00549410`. The
`location_check` site at 0x549749 sets EBX to 0x32 — 0x32 subtiles per axis, the
number net-packets.md:1025 reads — and pushes the packet's y (word [EBX+3]) and
then its x (word [EBX+1]), which fixes the two stack slots.

## What the oracle pins

The oracle compares the getter call sequence with the record each call was
handed, the answer, EBX, ECX, EDX, ESI, EDI and EBP after the run, ESP at the
`RET 8` and the value the call returns, over the cases printed by
`tools/emu/unit_reach_check.py --exe /path/to/game.exe --mutation-check` (run
2026-12-15: `ok: 32 cases`; 11 fixed cases leave the rest up to `--count` random
with their own unit block, record, decoy record, type, range, subtiles and getter
answers).

The `--mutation-check` run prints one `caught` line per planted model defect, each
caught by the fixed cases alone: the
type read one dword below its slot, the type gate dropped, 3 admitted to the
static set and the static set turned into 2, 3 and 5, the record taken from +0x28
where a decoy record waits, the static pair read from the wrong slot or with the
two slots exchanged, the null-record gate dropped, each getter call dropped,
either getter answer dropped and the two getter answers exchanged, the stack
words exchanged or taken signed rather than as words, either comparison dropped,
the JNS/NEG magnitude dropped, the comparison read unsigned, the range compared
with `>=` rather than `>`, the range ignored, the two comparisons in the other
order, the two answers exchanged, ECX taken as the y word on both passing routes
and EDX taken as the whole argument slot, ESP left four bytes off and ESI and EDI
taken as clobbered.

Two details the cases pin through the real code: a static type whose +0x2c slot
is null faults on the read at +0xc, so the case list keeps a record for those
types, and the top-bit case (a static x of 0x80000011 against a word of 0x11)
leaves ECX at 0x22: signed INT_MIN does not exceed the range, so ECX holds the
zero-extended y argument, while an unsigned comparison would have refused it.