# The three-stat pass — FUN_006275b0

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly
of `0x6275b0..0x6276b5`, measured 2026-12-23. collision.md:4240 names `FUN_006275b0(owner)` as
the item detach's `update` call and leaves its body untraced; this page reads it and ties it to
`tools/emu/stat_cap_pass.py`.

## Reading

One stack word, a unit, and the function ends `ret 4`. Three blocks then do the same thing for
three pairs of stats: id 10 against id 11, id 8 against maxmana (id 9) and id 6 against maxlife
(id 7). ItemStatCost rows are 0x144 bytes at `[0x744304]+0xbcc` with their count at `+0xbd4`
(stats.md:100), so block *n*'s row is that far on from the rows.

```asm
006275b0  push ebp / mov ebp, esp / push esi / mov esi, [ebp + 8]   ; the unit
006275b7  test esi, esi / je end                                    ; no unit, nothing
006275bf  push ebx / mov ebx, [esi + 0x5c]                          ; its stat list
006275c3  test ebx, ebx / je end
006275cb  mov eax, [0x744304]                                       ; the data tables
006275d0  cmp dword ptr [eax + 0xbd4], 0xa                          ; their count against id 10
006275d7  push edi                                                 ; (a register save, not an arg)
006275d8  jle no_row
006275da  mov eax, [eax + 0xbcc] / add eax, 0xca8                  ; 10 * 0x144 on from the rows
006275eb  push eax / mov edi, 0xa0000 / call 0x624f60              ; the unit's value of stat 10
006275f6  mov edi, eax                                             ; ... and the constant is dead
no_row:   xor edi, edi                                              ; a table short of the row: zero
006275f8  push esi / call 0x625db0                                 ; the value of stat 11
006275fe  cmp edi, eax                                             ; only when the first is higher
00627600  jle next                                                  ; signed, so negatives count
00627602  sub eax, edi                                             ; the difference between them ...
00627604  je next
00627606  push 0 / push eax / push 0xa / push ebx                  ; ... added to stat 10
0062760c  call 0x627030                                            ; (list, id, delta, flag) RET 0x10
next:     [esi + 0x5c] is re-read at 0x627611 and the block runs again for
          id 8 against maxmana (`FUN_00625d60`) with 0x80000, then at
          0x627661 for id 6 against maxlife (`FUN_00625d10`) with 0x60000.
end:      pop edi / pop ebx / pop esi / pop ebp / ret 4            ; EAX is the last call's
```

Measured here, and worth writing down because the disassembly invites a wrong reading:

- The three constants `0xa0000`, `0x80000` and `0x60000` are moved into EDI and then overwritten
  by `mov edi, eax` at 0x6275f6 / 0x627646 / 0x627696, before anything reads them. No case can
  see them; they are dead stores in stock game.exe.
- A table whose row count is not above a block's id leaves that block's value at zero rather than
  dropping the block: `FUN_00625db0` and its two friends still run, and with a source stat above
  zero the difference is still added to the list.
- The comparison is signed (`jle`), so a negative source stat keeps the block alive.
- Each block re-reads `[unit + 0x5c]`, so a stat list replaced between blocks reaches the next one.

Adding the difference of two stats through `FUN_00627030` is the same move
`stats_apply_list` (`FUN_006274f0`) makes for an item's entries; the effect on stat *n* is to
bring it down to its companion's value when it sits above it.

XrefsTo (measured 2026-12-23) finds two callers: `FUN_0055c730` at 0x55c83b and `FUN_004c0ec0`
at 0x4c0f08, where it is the item detach's `update` argument.

Not traced: what stats 6, 8, 10 and 11 are named in ItemStatCost.txt (7 is maxlife and 9
maxmana, names.tsv), and whether the dead constants were meant to be a floor.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006275b0` | `stat_cap_pass` | One stack word, a unit, `ret 4`. For each of (id 10 from id 11), (id 8 from maxmana) and (id 6 from maxlife): takes the unit's value of that row through `FUN_00624f60` when `[0x744304]+0xbd4` is above the id — zero when the table is short of it — reads the companion through `FUN_00625db0`, `FUN_00625d60` or `FUN_00625d10`, and when the first is the higher one (signed) adds the difference to the stat list at `[unit+0x5c]` through `FUN_00627030(list, id, delta, 0)`. Each block re-reads that list. Callers `FUN_0055c730` and `FUN_004c0ec0`. Run: `cd tools/emu && .venv/bin/python stat_cap_pass.py --exe /path/to/game.exe --mutation-check` | not ported |

## What the oracle checks

Each case stages its own tables pointer at `[0x744304]` with a chosen row count and rows base,
allocates one or two units whose `+0x5c` points at a stat list planted with a pattern, then
calls the function with that unit. Each callee it reaches is hooked as a recorder — the three
source getters, the row's value lookup (answered per row address, so one block cannot take
another block's value) and the stat-list add. A case compares the recorded calls in order and
word for word with the model's.

Fixed cases cover the three blocks each taking their difference, none of them taking one, a
table one row short of each id, an empty table, a list replaced between blocks, equal values, a
negative source stat, a null unit and a unit in the second slot. The planted defects step
the row bound by one, leave the row offset unscaled, read the dead constant as the value, drop
a block whose row is missing, flip the difference's sign, compare unsigned, pass each id one
higher, put a nonzero word where game.exe pushes zero, cache the list instead of re-reading it,
run the blocks in the other order, skip the guards and compute the difference without adding
it. Each is caught:

```sh
cd tools/emu && .venv/bin/python stat_cap_pass.py --exe /path/to/game.exe --mutation-check
python3 tools/gaps.py            # 006275b0 as oracle
```