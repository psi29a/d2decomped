# SOURCE: a client spawn of one of five record ids at a unit's own spot — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `004ae400`. Read from
the disassembly (239 bytes, `0x4ae400..0x4ae4ee`, no prologue and a plain
`RET`) and run by `tools/emu/unit_pos_spawn.py` (`--mutation-check`), which
hooks the six callees, plants the unit, its seed, its type and its path per
case, and compares the call log with each hook's arguments, the new seed pair
and the bit at `+0xc8` of the spawned block. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm
0x4ae400 0x4ae4ee`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004ae400` | `unit_pos_spawn` | Naked: ESI the unit, no stack word, a plain `RET`, nothing handed back. Steps the unit's seed `{+0x20, +0x24}` through the `0x6ac690c5` multiply and adds the old high word, storing both back; the new low word mod 5 through the `0xcccccccd` divide picks one of five dwords at `0x6da5dc` as the record id. The unit's own type then selects its position twice over: types 2, 4 and 5 read the static path's `+0xc` / `+0x10` with no null check, the other types call `FUN_00648900` then `FUN_006488c0` on `+0x2c`, a null path answering 0. `FUN_004cdb40(unit, record id, x, y, 0, 1)` (`RET 0x10`) makes the unit; a nonzero answer goes through `FUN_00621ce0` twice with the arguments swapped between the two calls, then `FUN_004da000` and `FUN_004da620` with 1, and its `+0xc8` takes bit `0x40000`. Three call sites: `FUN_004af2e0` at `0x4af3b1`, `FUN_004af6a0` at `0x4af7f5` and `unit_client_event_hook` at `0x4ae5cd` for event codes `0x1f1`..`0x1f4`. | Not compared with d2d yet |

## The row and the seed

The unit's seed pair at `+0x20` / `+0x24` steps through the `0x6ac690c5`
multiply that `monster_crit_roll` (names.tsv row `005a5560`) and
`missile_period_spawn` describe for the same two fields: the new low word is
`lo * 0x6ac690c5 + hi`, the new high word the carry, both stored back at
`0x4ae416` and `0x4ae426`.

The divide by five uses the `0xcccccccd` magic with `SHR EDX,2` and
`LEA EDX,[EDX+EDX*4]`, so ECX ends as the new low word mod 5. The oracle
checked that magic against `x % 5` across the 32-bit range, which is why the
`CMP ECX,0x5` / `JL` at `0x4ae42b` and the internal error at line `0x174`
below it are unreachable: no case reaches them.

That remainder picks one of five dwords at `0x6da5dc`, read into EBX as
`[remainder*4 + 0x6da5dc]`. The five are `0x196`, `0x19a`, `0x19f`, `0x1a2`
and `0x1a5`, read out of the PE's `.rdata` section; the sixth dword after them
is `0x2` and belongs to the next table. The picked id becomes EDX, the record
id argument of `FUN_004cdb40`.

## The position window

The unit's own type at `[ESI]` selects how its position is read, twice over
with the same test. Types 2, 4 and 5 read the static path's `+0x10` (y) and
`+0xc` (x) with no null check, so a type-2 unit whose `+0x2c` is null faults on
the read at `0x4ae480`. The other types call `path_get_y` (`FUN_00648900`) then
`path_get_x` (`FUN_006488c0`) on `[ESI+0x2c]`, each taking the path record as
its one stack word, and a null path answers 0 for both. That is the dispatch
`unit_pos` (names.tsv row `00620870`) performs, inlined here.

## What the oracle pins

Thirty-one planted model defects, each caught at the default `--count 60` and
at `--count 1`: the LCG's high word dropped, its add dropped, its multiplier
wrong, the seed not stored back, each seed offset wrong, the divide divisor
wrong, the mod wrong, the remainder off by one, the record table offset wrong,
the record id wrong, the type test dropped and inverted, the type window
widened and narrowed, type 2 dropped from the static set, the static x and y
swapped, the two position getters swapped, the null-path test dropped, its
answer wrong, the spawn arguments wrong, its skill and level words wrong, its
answer ignored, a zero answer continuing, the two `FUN_00621ce0` calls swapped
and one dropped, the motion flag value wrong and dropped, and the `+0xc8` bit
wrong and dropped.

Fixed cases cover one seed per remainder so each of the five record ids is
seen, a type-2, type-4 and type-5 unit on the static branch, type-3 and type-6
units through the getters, a type-2 unit with a null path that faults, a null
path through the getters, a spawn that answers zero, a seed whose high word
carries into the new low and the maximum seed. Forty-five more are random at
the default count. Every case that returns also pins `ESP` against the stack
the plain `RET` leaves and `EIP` at `emu.RET_MAGIC`; the null-static-path case
is an expected-fault check instead: the run faults on the read at `0x4ae480`,
the model predicts that fault, and no return-state assertion runs for it.

The five seeds were measured against the run rather than assumed: with the low
word 0, 10, 8, 5 and 3 and a high word of 0 the new low words are `0x0`,
`0x2bc1a7b2`, `0x56348628`, `0x15e0d3d9` and `0x4053b24f`, whose mods 5 are 0
through 4. The spawn hook answers with a block of its own, distinct from the
planted unit, so the `+0xc8` write cannot land on the parent and still pass.