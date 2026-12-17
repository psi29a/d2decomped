# FUN_005dd2d0 — `table_row_word_has`

A small membership test with four callers: `FUN_005e27a0` (three call sites),
`FUN_005ee5d0`, `FUN_005eeb70` and `baal_minion_wave_subthink` (`FUN_005ef010`). It
takes the record in ECX and the search value in EDX and answers with a plain RET.

## The disassembly (0x5dd2d0..0x5dd32c)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x5dd2d0 / 0x5dd2d2 | `TEST ECX,ECX`, `JZ` | a null record answers 0 (0x5dd300) |
| 0x5dd2d4..0x5dd2d9 | `MOV EAX,[ECX]`, `CMP EAX,0x1`, `JNZ` | only records whose kind dword at +0 is 1 continue |
| 0x5dd2db..0x5dd2e0 | `MOV EAX,[ECX+0x4]`, `TEST`, `JL` | the index at +4 must be non-negative |
| 0x5dd2e2..0x5dd2ee | `MOV ECX,[DAT_00744304]`, `CMP EAX,[ECX+0xa80]`, `JGE` | the index must sit below the row count at `[DAT_00744304] + 0xa80` |
| 0x5dd2f0..0x5dd2fe | `IMUL EAX,EAX,0x1a8`, `ADD EAX,[ECX+0xa78]`, `TEST`, `JNZ` | the row is `[DAT_00744304] + 0xa78` plus index times the 0x1a8 stride; a zero row answers 0 |
| 0x5dd303..0x5dd325 | `ADD EAX,0x170`, then a counter loop | the eight sign-extended words at row + 0x170 are compared against EDX; a match answers 1 (0x5dd326), running past the eighth answers 0 |

The row layout matches the id resolution described in `id-xy-node-search.md`: the
same `DAT_00744304` block, the same base at +0xa78, the same count at +0xa80 and
the same 0x1a8 entry stride. This function differs in what it reads from the row:
a fixed list of eight words at +0x170 rather than the single word at +2.

## The oracle

`tools/emu/table_row_word_has.py` publishes a fake `DAT_00744304` block (base at
+0xa78, count at +0xa80), fills each row's eight words at +0x170 and calls the
function with a record and a value; the single observable is EAX. Cases cover a
match in the first slot, a match in the last slot, a value absent from the list, a
record whose kind is not 1, a negative index, an index past the count, a match in
the second row, and a negative word matched through sign extension. Mutants
`kind_test_dropped`, `only_first_word_checked`, `list_length_is_nine`,
`offset_is_one_seventy_two`, `word_zero_extended` and `always_one` plant a skipped
kind test, a one-word compare, a nine-word scan, a list read one word early, a
zero-extended word and a constant 1; each is caught when a fixed case shows the
bent expectation disagreeing with the real run.

One observation worth carrying into any port: the word compare is a sign-extended
16-bit value (`MOVSX`), so a list word of -3 matches a value of -3 but not a value
of 0xfffd read as an unsigned 16-bit.