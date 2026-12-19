# FUN_00540cd0 — `event_node_release`

The event node's drop: ESI holds a 0x30-byte node from the manager at `[EDI+0xb8]`
and the function is a frameless leaf with no stack arguments, ending in a plain
`RET`; EAX answers the new flags word on one path and the node block on the
other. The nine call sites `XrefsTo 0x540cd0` measured on 2026-12-19 are two
each in events_run_class0 (d2d label, 00540fcf/0054103e) and FUN_00541060
(005410cf/0054113e), two each in events_run_class3 (005411ca/00541229),
FUN_00541240 (005412aa/00541309) and FUN_00541320 (0054138a/005413e9), plus
one each in FUN_00540e60 (00540e8c), owner_event_list_drop (00540f03) and
FUN_00540ea0 (00540ec8). The runner rows say when this is reached: a timed run
drops each node whose frame has come, events_run_class0's untimed pass drops
one flagged 8, owner_event_list_drop walks its owner's chain one node at a time
(its own names.tsv row). game-frontier.md lines 25–45 describe the manager:
five unit classes of 64 timed lists at `+4 + (class*0x40 + bucket)*4`, an
untimed list at `+0xa04 + class*4`, the walk's next node at `+0xa18` and the
node blocks at `+0xa1c`; a block is 0x7088 bytes with its free head at
`+0x7080` (event_block_alloc, 00540bb0). Node fields come from the builder
event_node_new (00540df0): `+0x8` the owner unit, `+0x10` the class index,
`+0x1c`/`+0x20` next/previous, `+0x24`/`+0x28` the owner list's links.

## The disassembly (0x540cd0..0x540de0)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x540cd0..0x540ce7 | flags word `[ESI+2]` test bit 0; EBX pushed, `[EDI+0xb8]` loaded into it regardless of the branch; bit set: EAX ORs 8, the word is stored back and `RET` answers that value | a node already running takes the removed-while-running flag and leaves through the front door — nothing else in this function touches it |
| 0x540ce8..0x540cf3 | walk pointer `[EBX+0xa18]` compared with the node; on a match it is moved to the node's `next` | the drop first steps past the node if a run is standing on it, so the walk does not see a half-unwoven node |
| 0x540cf9..0x540d42 | predecessor `[ESI+0x20]`: nonzero patches its `next` to this node's `next`; zero reads class from `+0x10`, kind from `+0x4`, the table `0x6e0b9c[class]` and a slot address, then stores `next` there | a woven node is unlinked through its predecessor; a head-of-list node instead writes its successor straight into whichever head slot owns it — `kind == -1` picks the untimed slot `mgr + table[class]*4 + 0xa04`, any other kind decodes the frame word (low six bits, bit 31 as a sign flag; flagged v ≥ 1 becomes v − 64, the same arithmetic unit_class_bucket_addr at 00540b70 performs) and picks `mgr + (table[class]*0x40 + decoded)*4 + 4` |
| 0x540d44..0x540d8e | successor `[ESI+0x1c]`: nonzero gets its `prev` patched to this node's `prev`; zero and kind ≠ −1 compute the same bucket index over base `0x504` — the second array whose shape matches unit_class_bucket_addr (frontier-ring.md line 324 leaves its purpose unconfirmed) — and store `prev` there only when that word still holds this node | a woven node unwinds both links; a tail node replaces its bucket's `0x504`-base slot, and the equality test keeps the store away when another node has since taken the slot |
| 0x540d90..0x540db8 | owner word `[ESI+8]`: zero skips; otherwise the `+0x24` next is patched through its `+0x28`, and a zero `+0x28` makes the node call the setter FUN_00553970 with (owner, next), else patch `+0x24` | the owner's private chain unwinds too; when this node headed it, the head is replaced through the null-safe setter, which runs even for a zero successor and whose result is not read |
| 0x540dbd..0x540de0 | block `= [EBX+0xa1c]`, old head from `[block+0x7080]`; node's `next` = old head, `prev` = 0, the block's free head becomes the node; flags word forced to 2; EBX popped and `RET` answers the block | back to the block's free chain with only the free flag set, and EAX carries the block pointer |

Three facts pin the model. First, the owner word at `+0x8` is read and left in
place: owner_event_list_drop zeroes it after its own call (its names.tsv row),
so a release of an owned node keeps the stale owner unless the caller cleans it. Second, the two head-slot writes take different bases — timed
buckets at `+4`, untimed at `+0xa04`, and the tail check over base `0x504` with
an equality test — so a wrong base or a dropped equality changes which slot
absorbs the successor. Third, the setter at 0x540db8 runs for real even when
the owner list is empty of a successor: `[owner+0xdc]` receives the zero next
exactly as it would receive a node.

## The oracle

`tools/emu/event_node_release.py` replays the function under Unicorn against a
fake manager block planted over a zeroed guard (a flagged bucket can decode to
a negative slot index, which lands in the guard), fake neighbour nodes whose
patterns make any missed write a mismatch and an owner object with the real
setter FUN_00553970 left intact, so `[owner+0xdc]` comes back as evidence of the
promotion branch. Each run compares the node images, the watched manager words —
including the old free head, re-planted per pass so each mutant reads the same
stale input — and the final registers (EAX answers, ESP ends at the return slot,
EBX survives) against an instruction-level transcription. Seven fixed cases
cover the early bit-3 path, a mid-list timed node with both patches and a woven
owner chain, a tail replacement reached through the `0xa18` advance, a tail
mismatch, a head-of-untimed-list replacement, a flagged kind of −22 with an
owner promotion whose next is zero, and a solo owner on a tail match;
`--count` adds random draws of the same pools. Twelve planted model defects are
each caught by that run at the default count and at `--count 1`.

This page covers the drop only. The construction side is documented at
game-frontier.md lines 25–45 with event_node_new, the free-chain block at
event_block_alloc (00540bb0) and the two walk-and-run families in
events_run_class0/events_run_class3; the setter FUN_00553970 and its getter are
the owner-list pair described on the owner_event_list_drop row.