# The stat-list key search, `FUN_00624b90`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x624b90 0x624bc5` on 2026-12-14.  d2d has no counterpart of
it yet: the stat list is described in [stats.md](stats.md), which names
`FUN_00624b90` as the search behind the list at unit +0x5c.  The oracle is
`tools/emu/stat_list_exact_index.py`; it runs game.exe's own code with no files
and no MPQs:

```sh
cd tools/emu && .venv/bin/python stat_list_exact_index.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00624b90` | `stat_list_exact_index` | EAX a stat list, EDI a key.  Binary search of the 8-byte entries (the array at list +0, the count a signed word at +4): the index of the entry whose key equals EDI, else -1 | not ported |

## `FUN_00624b90` (`stat_list_exact_index`)

53 bytes:

```
00624b90  PUSH EBX
00624b91  MOV  EBX,[EAX]            ; EBX = the entry array (list +0)
00624b93  PUSH ESI
00624b94  MOVSX ESI,word ptr [EAX+0x4]   ; ESI = the count, sign-extended from a word
00624b98  XOR  ECX,ECX              ; ECX = low = 0
00624b9a  TEST ESI,ESI
00624b9c  JLE  0x624bbf             ; a count of 0 or negative skips the loop
00624b9e  MOV  EDI,EDI              ; no-op, kept by the compiler
00624ba0  MOV  EAX,ESI              ; loop head: high
00624ba2  SUB  EAX,ECX              ; high - low
00624ba4  CDQ
00624ba5  SUB  EAX,EDX
00624ba7  SAR  EAX,0x1              ; (high - low) / 2, floored
00624ba9  ADD  EAX,ECX              ; EAX = mid
00624bab  MOV  EDX,[EBX + EAX*0x8]  ; the key dword of entry mid (stride 8)
00624bae  CMP  EDI,EDX              ; the key against that entry, signed
00624bb0  JLE  0x624bb7
00624bb2  LEA  ECX,[EAX + 0x1]      ; key > entry: low = mid + 1
00624bb5  JMP  0x624bbb
0x624bb7  JGE  0x624bc2             ; key == entry: leave with mid in EAX
0x624bb9  MOV  ESI,EAX              ; key < entry: high = mid
0x624bbb  CMP  ECX,ESI
0x624bbd  JL   0x624ba0
0x624bbf  OR   EAX,0xffffffff       ; the key is absent: EAX = -1
0x624bc2  POP  ESI
0x624bc3  POP  EBX
0x624bc4  RET
```

Both arguments are in registers: EAX the list and EDI the key.  `EBX` and `ESI`
are pushed and popped on the way out, so they come back as they went in; `ECX`
and `EDX` are scratch (`CDQ` writes `EDX`, and `MOV EDX,[...]` loads the entry).
`EDI` is only compared, and the `MOV EDI,EDI` at `0x624b9e` writes nothing.  The
`RET` carries no immediate.

Three things about the count.  It is a **word** at list +4, sign-extended with
`MOVSX`, so the two bytes above it are ignored and a count of 0x8000..0xFFFF is
negative.  A count of 0 or negative takes the `JLE` at `0x624b9c`, which lands on
`OR EAX,0xffffffff` with EAX still holding the list pointer, so the answer is -1
and the array is not read.  The stride is 8 bytes and only the first dword of
each entry is compared: the entries are `{key, value}` pairs, the key being
`stat << 16 | layer` as [stats.md](stats.md) records.

The comparisons are signed, so a key with bit 31 set sorts below zero.  Keys come
from `stat << 16 | layer`, which stays below 0x80000000 for the stat ids in use,
so the signed order is the order the array is built in.

The answer is the index of a matching entry, and -1 in three situations: the key
is absent, the count is 0 or negative, and the count word sign-extends to a
negative number.  Note what the absent case does **not** do: it gives -1 where
the neighbour `0x00624bd0` (`stat_list_insert_index`) gives the insert point.

## The neighbours

`0x00624bd0` (`stat_list_insert_index`) is the same 53-byte shape with the two
exits swapped: on a match it answers -1, and when the loop ends it answers `ECX`,
the low bound, which is the insert point.  `0x00624c10` (`stat_list_find_index`)
runs the same bisection with a frame (`PUSH EBP; MOV EBP,ESP`) and the key at
`[EBP+8]`, a stack argument.  The three read the list the same way: the array at
+0 and the count as a signed word at +4.

Callers of `FUN_00624b90` (XrefsTo, 2026-12-14): 12 call sites in 11 functions —
`FUN_00624ed0`, `FUN_00624f60`, `FUN_00624fe0`, `FUN_006250b0`, `FUN_00625150`,
`FUN_00625870`, `FUN_006258d0`, `FUN_00626200` (two sites, `0x626543` and
`0x6265b7`), `FUN_00627030`, `FUN_006270b0` and `FUN_00627170`.  Two of those
are the writers named in names.tsv: `FUN_00627030` is the stat-list add reached
through `set`/`add_stat_thunk` (`0x00627250`, `0x006272a0`), which looks the key
up before it inserts or removes an entry, and `FUN_006270b0` is its SetStat
sibling.  [skills.md](skills.md) records the same chain at `FUN_00627150`:
"FUN_006270b0 finds the stat's entry (FUN_00624b90) or, for a non-zero value,
creates it (FUN_00624c80)".

## The oracle

`tools/emu/stat_list_exact_index.py` builds the list header and the entry array
in the emu heap for each case: the array holds the case's keys with distinct
value dwords (`0x5100 + i`), the guard bytes past the last entry are `0xC0C0`,
and the two bytes above the count word can hold a stale half-word.  Then it runs
the real search and checks `EIP` at the return sentinel, `EAX`, both blocks byte
for byte and `EBX`/`ESI`/`EDI`/`EBP` across the pushes.

The 13 fixed cases announce a boundary each: the first, middle and last entry,
an absent key below, between and above the entries, an empty list, a count word
of 0x8000, a stale high half-word, a key above the entries, keys with bit 31 set,
a count below the array the case built, and a key that equals entry 0's value.
The random cases draw a list of up to eight ascending keys, a key that is one of
them, below the list or anywhere in range, and a count field that is
sometimes 0, 1, the length, 0xFFFF or 0x7FFF.  Seven mutants are planted in the
model: `count_unsigned`, `count_dword`, `count_off_by_one`,
`empty_returns_zero`, `stride_four`, `unsigned_compare` and `absent_returns_lo`.
The run prints `ok: 32 cases for FUN_00624b90 stat_list_exact_index`, one
`caught FUN_00624b90.<claim>` line per mutant and `mutants ok`; `--count 1`
gives the 13 fixed cases with the same seven mutants.