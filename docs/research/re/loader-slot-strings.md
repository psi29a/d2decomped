# FUN_005234d0 — `loader_slot_strings`

An argument-free filler with no callers of its own: two call sites reach it, `0x51e281`
in `slot_string_pair_check` (slot-string-pair-check.md) and `0x521e75` in `FUN_00521dc0`
(XrefsTo, measured 2026-12-13). It fills three (size word, buffer pointer) pairs from
built-in name tables, and it refuses to run when either of the first two pointers is
already set.

## The disassembly (0x5234d0..0x5239b8)

| Address  | Instruction                                | Role                                                    |
|----------|--------------------------------------------|---------------------------------------------------------|
| 0x5234e3 | `CMP [0x882744],0` / `JNZ 0x523999`        | the first slot already holds a buffer                   |
| 0x5234f0 | `CMP [0x882750],0` / `JNZ 0x523999`        | the second slot does                                    |
| 0x523516 | `CALL FUN_006823fd`                        | path builder: stack buffer, `"%s\%s.gid"`, `"font"`, `"font"` |
| 0x523529 | `CALL FUN_00523480`                        | `(&[0x882740], buffer)` answers a buffer or zero        |
| 0x523537 | `JNZ 0x523673`                             | a registered name skips the table rebuild               |
| 0x523638 | `CALL FUN_0041b650`                        | the Storm load of the permuted key table                |
| 0x52368e | `CALL FUN_006823fd`                        | second format, `"%s\%s.clh"`                            |
| 0x5236e9 | `MOV [0x882750],EAX`                       | the second name, then `JNZ 0x523828` on a good answer   |
| 0x5237ef | `CALL FUN_0041b650`                        | the same key table, loaded a second time                |
| 0x523828 | `CALL FUN_0051bec0`                        | the expansion test; `JZ 0x52395d` skips the third block |
| 0x52383a | `MOV ESI,0x6e020c`                         | 26 bytes copied into `[EBP-0x48]` (MOVSD.REP + MOVSW)  |
| 0x523924 | `CALL FUN_0041b650`                        | the load of the permuted third source                   |
| 0x523958 | `MOV [0x88274c],EAX`                       | the third slot's pointer                                |
| 0x523966 | `MOV dword [0x730190],0`                   | the loader word cleared on the way out                  |
| 0x523990 | `CALL FUN_00681a48`                        | the stack cookie check                                  |
| 0x52399e | `CALL FUN_00408090` + `CALL FUN_00408a60`  | the guard's internal-error report, then `exit(-1)`      |

The guard block pushes 0x213 as the line number and the empty string at 0x6CC837 into the
report, so a caller that reaches this with a slot occupied stops the process.

## The three slots

| Slot   | Size word | Pointer    | Name source                          |
|--------|-----------|------------|--------------------------------------|
| first  | 0x882740  | 0x882744   | `"%s\%s.gid"` through `FUN_00523480` |
| second | 0x882748  | 0x882750   | `"%s\%s.clh"` through `FUN_00523480` |
| third  | 0x882754  | 0x88274c   | the permuted source at 0x6E020C      |

`loader_word_get` (0x523a00) reads the cleared word and `loader_word_pick` (0x523ab0)
selects between 0x882744 and 0x88274c, so the third pair lives at the lower address on
purpose.

Each load passes a size of 0x400 into the size word before calling `FUN_0041b650`
(`ret 0x14`, arguments name, buffer, size word, 1, 0). The answer then goes through one
shared tail: a zero buffer or a zero size stores zero, a nonzero answer from `FUN_005232b0`
(the terminator helper) keeps the buffer, and a zero answer frees it through `FUN_00416710`
(`ret 4`). That tail is `FUN_00523480` (`loader_slot_file_load`, the first and second slots'
entry point): EAX the size word, ECX the name; the 0x400 prefill and the free helper's
ignored answer are pinned by `tools/emu/loader_slot_file_load.py --mutation-check`.

## The permuted names

The key table is the 20 bytes at 0x6E0234 (`"vwaxdnirosucflbgt\."` plus the NUL) and the
third source is the 26 bytes at 0x6E020C (`"vwaxdnirosucflbgt\.mpyeh"` plus the word 0x38).
Bytes were read with `DumpBytes`; the ASCII column of that dump reads reversed, so the
strings come from the hex bytes.

A name comes out of a table by walking an index list: the walk starts at index 4, each
output byte is `table[index]`, the next index is the list entry at the position just
written, and the walk stops after the entry that reaches the limit — 0x13 for the key
table, 0x1A for the third source. With the shipped tables and lists the three names are

```
data\global\sfx\cursor\wavindx.wav
data\global\sfx\cursor\curindx.wav
data\global\chars\am\cof\amblxbow.cof
```

The second slot rebuilds from the same key table with the second index list only when
`FUN_00523480` answered zero for the `.clh` name.

## The oracle

`tools/emu/loader_slot_strings.py` hooks the path builder, `FUN_00523480`, the Storm load,
the terminator helper, the expansion test, the free and the internal-error pair, and feeds
each case its own key table, third source and answer sequence; the recorded tuples carry
the calls in order with the seven global words afterwards. The cookie check at `FUN_00681a48`
stays unhooked because its stand-in trampoline would clobber EAX. Fixed cases cover the
happy path, a registered first name, a failed first load with the expansion test answering
zero, a busy slot on either side, keeps answered zero, loads with a zero size and a held
second name. The eighteen mutants drop the two guards, invert the guard test, hand the path
builder the other format, drop or mis-write the first answer, move the permutation start or
its limit, swap the index list, swap the key dwords, invert the keep test, drop or
mis-point the free, drop the expansion test, drop the loader-word clear and take the second
slot's fallback after a good answer; the run is green at the default count and at
`--count 1`.
