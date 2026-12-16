# SOURCE: the corpse take permission — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `0057faf0`, the gate
collision.md "Taking one's corpse" says `player_take_corpse` runs before it
touches the corpse. Read from the disassembly (120 bytes, `RET 0x4`) and its
callees; run by `tools/emu/corpse_take_permitted.py` (`--mutation-check`),
which hooks each callee and records the registers and stack words it is
handed. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x57faf0 0x57fb66`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0057faf0` | `corpse_take_permitted` | Takes the corpse in EAX and the taker in ESI, the caller's own registers, with the game pointer as its one stack argument. Three guards run first and each one is the internal error path of runtime-support.md: a null taker aborts at line 0x38d, a null corpse at 0x38e and a taker whose first dword is not 0 at 0x38f. Then `FUN_0063d450` of the record at corpse + 0x60 gives an owner id; when the taker's own id at + 0xc equals it the answer is 1 with no further call. Otherwise `FUN_00552f60` (game, type 0, that owner id) names a unit and, when one is found, `FUN_0055b300(unit, taker, 1)` answers with its value; no unit found answers 0. One caller (XrefsTo, measured 2026-12-15): `player_take_corpse` at 0x57fb90 | not compared with d2d yet |

## The three callees

`FUN_0063d450(record)` returns -1 for a null record or one whose +0 is not the
inventory magic 0x1020304, and otherwise `[record + 0x24]`, the owner id
inventory.md's `inventory_set_owner_id` (0x63d430) writes. `FUN_00552f60(base,
type, id)` is fatal at line 0x2d2 on a null base; type 0 heads the chain at
`base + 0x1b20` and types 1 to 4 head `[[0x6e10e0 + type * 4] + (id & 0x7f) *
4 + base]`, other types give no chain. It walks that chain on +0xe4 looking for
a unit whose +0xc is `id` and returns it, or 0. `FUN_0055b300(self, other,
mask)` is the relation test of party.md "The unit relation list (server)": the
node's flags masked, or 0 without a node. Mask 1 is the loot bit.

## What the oracle pins

Twenty-three planted model defects, each caught: the taker guard, the corpse
guard and the first-dword guard dropped, each of the three abort lines swapped
with another, the report's text pointer or call-site address wrong, the exit
code 0 instead of -1, the error path returning instead of exiting, the record
read from the dword after +0x60, the taker id read from +0x10, the owner match
branch dropped or answering 0, the lookup given the taker in place of the
game, type 1 in place of type 0 or the taker's id in place of the owner id, its
null result dropped, the relation call dropped, its operands swapped, its mask
2 instead of 1, its answer forced to 1 and the stack word left on the stack.
Fixed cases cover the owner match, a match and a mismatch with the loot bit set
and clear, a lookup that finds nothing, a null record, a null game pointer, an
answer with bits above the mask and a negative one, and each of the three
guards; 17 more are random at the default --count 32.

Two details the cases pin through the real code: the answer is the relation
test's value taken as it comes, so bits above the mask survive, and the owner
match is a plain equality on the two ids, so a corpse with no record (-1)
matches a taker whose own id is -1. The three guards run in that order, so a
null taker reports 0x38d even when the corpse is null too.