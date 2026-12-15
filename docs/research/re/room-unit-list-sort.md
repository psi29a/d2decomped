# SOURCE: the room unit-list sort — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `0064c0c0`. drlg.md
reads the room's primary unit list as the chain at room1 `+0x74`, sorted by
`FUN_006206b0`'s y value through the `+0xe8` links (drlg.md:1479:
"`FUN_00619ea0(room1)` calls `FUN_0064c0c0` to sort the primary unit list at
room1 `+0x74` by `FUN_006206b0`'s y value (links `+0xe8`), then returns its
head"), and reads `FUN_00619f60` as the accessor that hands back room1 `+0x74`
(drlg.md:1490). This row adds the reading from the disassembly and the oracle
run. Read from the disassembly (148 bytes, 0x64c0c0..0x64c152), from the head
accessor `FUN_00619f60` (0x619f60..0x619f83) and from the key `FUN_006206b0`
(0x6206b0..0x6206fe). Run by `tools/emu/room_unit_list_sort.py`
(`--mutation-check`), which hooks the two helpers, seeds a room, a head cell and
a chain of nodes with scripted keys, and reads the links, the head cell and the
registers back after the run. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x64c0c0 0x64c160`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0064c0c0` | `room_unit_list_sort` | One stack word, the room (RET 4): `FUN_00619f60` takes it in ECX and returns the address of the list head, whose first word is the head node, and the body walks that chain through the `+0xe8` link. At each step the signed key of the current node is compared with the signed key of its successor, both fetched by `FUN_006206b0` with the node pushed on the stack. A successor with the lower key moves in front of the current node: EBX, the node in front, takes the successor's link, or the head cell does while EBX is zero, the successor takes the current node's old successor, the current node takes the successor, and EBX becomes the successor. Equal or higher keys just advance the walk. EBX, ESI, EDI and EBP are pushed and popped, EDX keeps its incoming value, and EAX comes back as the head-cell address when no key call happened or when a first splice ended the walk, and as the last key answer otherwise. | not compared with d2d yet |

## The single pass and the flag it ignores

The splice sets a flag in a local at `[EBP+0x8]`, and the walk leaves it there.
At 0x64c146 the flag is compared with ESI, which the walk's own exit test has
just made zero, and the `JNZ` at 0x64c149 goes to 0x64c0e2 where the same zero
test sends the body to the epilogue. The fall-through reaches the epilogue as
well, so the flag decides nothing and the sort makes one pass. A list left in
descending order comes out with its lowest node spliced to the front and the
rest of the order kept, which the oracle pins with the four-node case.

An empty head node skips the walk: the `JZ` at 0x64c0d9 jumps past the
`PUSH ESI` at 0x64c0db to the `POP EDI` at 0x64c14c, so the two pushes and the
two pops stay paired.

## The key

`FUN_006206b0` takes the node as one stack word and asserts on a null node
(`PUSH 0x78a`). The node's first dword is its type: types 2, 4 and 5 read the
word at `+0x8` of the record at `[node+0x2c]`, and the other types call
`FUN_006489d0` on that record. The oracle hooks the key, so the scripted values
stand in for the record and its y coordinate.

## What the oracle pins

The oracle compares the call sequence with the room in ECX for the head accessor
and the node on the stack for the key, the `+0xe8` link of each node plus a
decoy node's, the head cell word, five registers, ESP at the `RET 4` and the
value the call returns, over 32 cases: 11 fixed cases plus 21 random ones with
their own chain length, key values and starting order.

Twenty-seven planted model defects, each caught by the fixed cases alone: the
head cell read at `+0x4` or taken from the room, the head accessor dropped, the
key called with the head cell instead of the node, the link read at `+0xe0`, the
comparison flipped, taken as `>=` or read unsigned, the two key calls swapped or
one of them dropped, the first key answer reused for the later ones, a key call
added at the tail, the link of the node in front, the head cell, the current
node's link or the moved node's link left unwritten, the node in front taken as
the current node after a splice, the walk advanced past the current node after a
splice, the walk restarted on the flag, EAX taken as the head cell or as zero,
and EBX, ESI, EDI and EBP taken as clobbered.
