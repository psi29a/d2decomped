# FUN_0045bf00 — `archive_mem_dump`

The D2Mem.txt pass that `game-srcfiles.tsv` attributes to `Src/Archive.cpp`. The
function takes no stack arguments, keeps a three-word threaded list on its own frame
and returns the tail word of that list once the drain has run. It opens the report
file through `CreateFileA`, prints a banner, pulls the heap records out one at a time
with `FUN_004124b0`, threads them into a list ordered by their size field, prints one
line per record and the totals, then walks the block iterator `FUN_004122f0` over the
caller's range printing one line per block whose payload carries a marker, and closes
the file.

## The file, the writer and the frame

`CreateFileA` runs through the import at 0x6cc19c as a stdcall of seven:
`("D2Mem.txt" at 0x6d69d4, 0x40000000, 0, 0, 2, 0x80, 0)`, and the handle lands at
EBP-0x14. Two lines go out first, "D2 MEMORY CHECK" and a rule of `=` characters.

The line writer at 0x45b960 is a cdecl helper of 61 bytes: it builds an argument list
from `[EBP+0x10]` onwards, calls `wvsprintfA` through 0x6cc4ac and then `WriteFile`
through 0x6cc1a8 with the handle at `[EBP+8]`. Its callers pop the pushes, so the
oracle hooks it with nstack 0 and reads the handle, the format and the arguments off
the stack, taking each argument as a string for `%s` and as a signed dword otherwise.

The frame holds the list in three words: the bias at EBP-0xc preset to 0, the anchor
at EBP-0x8 preset to its own address and the tail at EBP-0x4 preset to `~anchor`. The
handle sits at EBP-0x14, the running sums at EBP-0x2c (reserved), EBP-0x28 (max),
EBP-0x24 (the record count), EBP-0x20 (committed), EBP-0x10 (regions, reused as the
block count later) and EDI (size). The 0x128-byte template lives at EBP-0x170 with
its first dword preset to 0x128, and the second half of the function reuses EBP-0x18
for the block stream handle that `FUN_00412710` handed back.

## The record

`SMemAlloc(0x130, 0x711480, -2, 8)` runs through `FUN_00413020` as a stdcall of four
and hands back the record. Its two link fields at +0 and +4 are cleared, then a
`MOVSD.REP` of 0x4a dwords copies the 0x128-byte template onto record+8, so the tag
at template +0 lands on record +8 and the size at template +0x124 lands on record
+0x12c. A null result from the allocator would make that copy start at address 8; the
oracle does not draw one.

| Offset  | Field     | Role                                                      |
|---------|-----------|-----------------------------------------------------------|
| +0x0    | prev link | an absolute target when read negative, else a bias         |
| +0x4    | next link | the same encoding, pointing at the following record        |
| +0xc    | id        | the word `FUN_004124b0` writes into its output slot        |
| +0x10   | name      | 0x104 bytes, printed with `%s`                            |
| +0x114  | line      | printed with `%d`                                         |
| +0x118  | regions   | summed into EBP-0x10                                      |
| +0x11c  | committed | summed into EBP-0x20                                      |
| +0x120  | reserved  | summed into EBP-0x2c                                      |
| +0x124  | max       | summed into EBP-0x28                                      |
| +0x128  | blocks    | summed into EBX                                           |
| +0x12c  | size      | the sort key, summed into EDI                             |

## The disassembly (0x45bf00..0x45c2f7)

The enumeration loop calls `FUN_004124b0` with the id handed back by the previous
round (0 on the first round), the slot at EBP-0x18 and the template; a zero result
ends the loop.

| Address    | Instruction                                          | Role                                            |
|------------|------------------------------------------------------|-------------------------------------------------|
| 0x45bf22  | `CALL [0x6cc19c]`, handle into EBP-0x14              | the report file                                 |
| 0x45bf6f  | `CALL 0x4124b0` with the previous id                 | the next record, or the end of the list         |
| 0x45bf8e  | `CALL 0x413020` with 0x130, 0x711480, -2, 8          | the record block                                |
| 0x45bfae  | `MOVSD.REP` of 0x4a dwords onto record+8             | the template copy                               |
| 0x45bfc2  | `CMP [tail+0x12c], key`, unsigned                    | the search runs while the tail size is at or above the key |
| 0x45bfde  | walk `[P+4]` while `u32([P+4]+0x12c) > key`          | the insertion point                             |
| 0x45bff1  | `CALL 0x45bbe0` with w = record, m = 1, u = the spot | the splice behind the spot                      |
| 0x45c011  | `[record] = &anchor`, `[record+4] = tail`            | the append behind the tail                      |
| 0x45c036  | `*target = record`, `tail = record`                  | the target is `~tail` or `tail + bias`          |
| 0x45c04a  | `CALL 0x4124b0` again                                | the next round of the enumeration loop          |

The block at 0x45bfcc..0x45c00b unlinks a record whose +0 link is set, and it stays
dead on the paths the oracle drives: the two link fields are clear by the time the
branch is reached.

The report loop starts from the tail word clamped to 0 when it reads non-positive and
steps through +4 while the result reads positive.

| Address    | Instruction                                          | Role                                            |
|------------|------------------------------------------------------|-------------------------------------------------|
| 0x45c05c  | the column header at 0x6d6938                        | printed before the first record                 |
| 0x45c0ca  | `%10d` six times, then `%s:%d`                       | one line per record                             |
| 0x45c0db  | `ADD [EBP-0x2c]`, `ADD EDI`, `ADD EBX`               | reserved, size and blocks accumulate            |
| 0x45c0ff  | `ADD [EBP-0x20]`, `ADD [EBP-0x28]`, `ADD [EBP-0x10]` | committed, max and regions accumulate           |
| 0x45c108  | `ADD dword [EBP-0x24], 1`                            | the record count                               |
| 0x45c12f  | `NUM HEAPS`, then the six totals                     | the summary block                              |

The scan half opens the block iterator with
`FUN_00412710("SOURCE\D2HELL\Src\Archive.cpp", 0xf5)`, presets the 0x1c-byte info
struct at EBP-0x48 to 0x1c and the cursor at EBP-0x1c to 0, and then calls
`FUN_004122f0(stream, stop, &cursor, &info)` as a stdcall of four. The `stop` word is
the cursor of the previous round, 0 on the first. The rows below follow call order.

| Address    | Instruction                                          | Role                                            |
|------------|------------------------------------------------------|-------------------------------------------------|
| 0x45c1d3  | `CMP [EBP-0x38], 0x220`, then the two null tests     | the gate on info +0x10, +0xc and +0x8          |
| 0x45c1f7  | `end = cursor + size`, unsigned skip when cursor >= end | the scan range                               |
| 0x45c200  | four `CMP` against 0x4c4f4144, 0x4655434b, 0x54484953 and 0x4e4f5720 | the marker, stepped by 4          |
| 0x45c24e  | `TOTAL MEMORY`, `TOTAL ALLOC`, `TOTAL BLOCKS`        | the closing three lines                         |
| 0x45c2be  | `%8d`, `%50s`, `%s`, `%d` from the marker            | one line per matched block                      |
| 0x45c2c3  | `ADD EDI, [M+0x14]`, `ADD EBX, size`, count += 1     | the two sums and the block count                |

The tail calls `CloseHandle` through 0x6cc134 as a stdcall of one, drains the list
with `FUN_0045bd00` (node_chain_detach_2) over the tail word, and then puts the two
words back: with the tail reading non-negative the store goes to
`tail + (&anchor - [anchor+4])`, otherwise to `~tail`, and `[anchor+4]` takes the tail
word. EAX carries that tail word, so a list that drains cleanly hands back
`~(EBP-8)`.

## The oracle

`tools/emu/archive_mem_dump.py` runs game.exe against a Python transcription of the
function and compares the write log, the `CreateFileA` and `CloseHandle` records, the
`SMemAlloc` argument list, the calls into `FUN_004124b0`, `FUN_00412710` and
`FUN_004122f0`, the bytes the allocator handed out and the returned word. The report
literals are read out of the game.exe image at load time, so a changed string fails
the run rather than the comparison. Eleven fixed cases cover the empty list, a single
record, records appended at the tail, records spliced behind the tail, a walk that
steps twice, a block under the size gate, a block at the gate, a marker sitting inside
a block, two blocks where one is skipped, two blocks that both match and a block with
a null info field; the remaining random cases draw up to nine records with sizes drawn
from a small set and up to six blocks laid out at increasing offsets. Twenty-seven
mutants — the template tag, the allocator arguments, the record copy, the four sort
and search comparisons, the two splice arguments, the append stores, the column order,
three sums, the record count, the summary order, the four scan gates, the marker
order, the two scan sums, the `stop` word and the drain — are caught at the default
count and at `--count 1`.