# FUN_005c18e0 — `affix_pick_dispatch`

Forwards an affix pick to one of the two pickers, choosing on the item's
quality word. drops.md:525 reads the magic pass as "a prefix (`FUN_005c18e0` →
`FUN_005c1560` …, `FUN_005c12f0` …), then a suffix", and drops.md:878 lists the
pair with EDX 1. The body takes the item in ECX, a selector in EDX and four
stack words, and a plain `RET 0x10` takes those four words with the return.

`XrefsTo 0x5c18e0` lists six call sites in two functions, measured 2026-12-14:
`FUN_005565e0` at 0x556616 and 0x556660, and `FUN_00556a60` at 0x556a83,
0x556aa9, 0x556ade and 0x556b02.

## The disassembly (0x5c18e0..0x5c1930)

| Address  | Instruction                                | Role                                                     |
|----------|--------------------------------------------|----------------------------------------------------------|
| 0x5c18e5 | `MOV ESI,ECX` / `MOV EDI,EDX`              | the item and the selector, kept across the getter call   |
| 0x5c18e7 | `PUSH ESI` / `CALL FUN_0062a670`           | `item_data_30`, the item's quality word                  |
| 0x5c18ef | `CMP AX,0x1` / `JC 0x5c1914`               | the low word below 1, that is zero, takes the other leg  |
| 0x5c18f5 | `MOV EAX,[EBP+0x14]` … `PUSH 0x0`          | the four arguments and a trailing 0                      |
| 0x5c1909 | `CALL FUN_005c1560`                        | the picker with the trailing zero                        |
| 0x5c1914 | `MOV ECX,[EBP+0x14]` … `PUSH ESI`          | the four arguments and nothing after them                |
| 0x5c1926 | `CALL FUN_005c12f0`                        | the picker without it                                    |
| 0x5c192b | `POP EDI` / `POP ESI` / `POP EBP` / `RET 0x10` | the four arguments go with the return                |

The two picker tails were read to fix the word counts: `RET 0x18` at 0x5c14e5
and 0x5c14fa in `FUN_005c12f0` (six words) and `RET 0x1c` at 0x5c18c1 and
0x5c18d0 in `FUN_005c1560` (seven words). The getter is the one names.tsv puts at
item +0x30 and `name-list-pick-by-quality.md:17` labels the item's quality; it
takes one stack word and answers with `RET 4`, and its answer is compared as AX,
so the high half of the dword plays no part in the choice.

The caller words come off the two call sites read here. In `FUN_005565e0` the
first pick pushes `[item+0x68]`, 1, 1 and a 0-or-1 flag with EDX 1, the second
pushes `[item+0x74]`, 1, 0 and the same flag; `FUN_00556a60` pushes
`[item+0x68]`, 1, 1, 1 and then `[item+0x74]`, 1, 1, 0, both with EDX 1. So the
fourth word carries the row index the picker starts from and the picker's answer
goes straight into `FUN_00627ef0` / `FUN_00627fb0` as the picked row.

## The oracle

`tools/emu/affix_pick_dispatch.py` hooks the getter as the source of the quality
word and both pickers as recorders, so both legs run. It checks which picker ran
and the words it saw in order, the answer, the stack the `RET 0x10` leaves and
the preserved EBX/ESI/EDI/EBP. Run it as `cd tools/emu && .venv/bin/python
affix_pick_dispatch.py --exe <game.exe> --mutation-check`: `ok: 32 cases for
FUN_005c18e0 affix_pick_dispatch` with 14 `caught` lines and `mutants ok`, and
the same 14 at `--count 1` (`ok: 7 cases`) (run 2026-12-15). The mutants `quality_test_dropped`,
`quality_test_inverted` and `quality_word_not_masked` bend the choice;
`selector_dropped` and `first_argument_is_the_selector` bend the two registers;
`stack_args_rotated`, `stack_args_reversed`,
`third_stack_word_from_the_second` and `fourth_stack_word_dropped` bend the four
words; `trailing_zero_dropped`, `trailing_zero_not_zero` and
`classic_picker_gets_the_zero` bend what the trailing word carries;
`answer_not_returned` bends the answer; and `stack_not_cleaned` drops the four
words the `RET 0x10` takes off.

Fixed cases cover a zero quality, a quality of 1, a quality whose high half is
set with the low word clear, the suffix shape, a zero selector, a pick that
finds no row and a call whose words are at the extremes.