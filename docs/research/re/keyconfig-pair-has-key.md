# FUN_00469d90 — `keyconfig_pair_has_key`

The question the Configure Controls callers ask before they read a key: does
this function/slot pair carry a binding? ECX a function, EDX a slot, plain
`RET`, no stack arguments. The answer is 1 or 0 — controls.md's table of 114
ten-byte records at `0x7a6f90` (`{i32 function, u16 key, i32 slot}`, the
function at +0, the key word at +4 and the slot at +6) is scanned in order and
the first record with both fields equal decides: 1 when its key is a real
virtual key, 0 when the key is the `0xffff` "none". A pair with no record
answers 0 too, so the answer reads as "this pair has a key".

`keyconfig_key_of` (`FUN_00469aa0`, names.tsv) walks the same table and returns
the key word itself, which is why the UI callers pair the two: this one gates,
that one supplies the value.

## The disassembly (0x469d90..0x469dd6)

| Address  | Instruction                                | Role                                                     |
|----------|--------------------------------------------|----------------------------------------------------------|
| 0x469d91 | `XOR ESI,ESI` / `MOV EAX,0x7a6f96`         | the index and a pointer at record 0's slot field          |
| 0x469d98 | `CMP dword ptr [EAX-0x6],ECX`              | the record's function at +0 against the argument          |
| 0x469d9d | `CMP dword ptr [EAX],EDX` / `JZ`           | the record's slot at +6 against the argument              |
| 0x469da1 | `ADD EAX,0xa` / `ADD ESI,1`                | the next record, the index up                             |
| 0x469da7 | `CMP EAX,0x7a740a` / `JL`                  | the bound: `0x7a6f96 + 114*10`, so records 0..113         |
| 0x469dae | `MOV EAX,0xffff` / `XOR ECX,ECX` / `CMP AX,AX` / `SETNZ CL` | no record: `CMP AX,AX` sets ZF, so 0 |
| 0x469dbf | `LEA EAX,[ESI+ESI*4]` / `MOVZX EAX,word ptr [EAX*2+0x7a6f94]` | the match leg reads the key word through the index |
| 0x469dca | `XOR ECX,ECX` / `CMP AX,0xffff` / `SETNZ CL` / `MOV EAX,ECX` | 1 for a real key, 0 for `0xffff`; ECX carries the same answer |

The guard record just past the 114th sits at `0x7a7404`; its slot field at
`0x7a740a` is the loop bound that keeps it out of the scan, so a pair bound only
there answers 0.

`XrefsTo 0x469d90` lists 20 call sites, measured 2026-12-14, in
`d2d_dialog_keys_cache` (`FUN_004b7c60`, twice), `d2d_dialog_key_is_ok`
(`FUN_004b7970`, twice), `key_row_code_store` (`FUN_004535f0`),
`speech_box_char_key_match_or_skip` (`FUN_004a1870`), `FUN_0044c5e0`,
`FUN_0044ce90` (twice, the stand-still poll net-join.md describes) and
`FUN_00453640` (eight times) and `FUN_004a4fa0` (three times).

## The oracle

`tools/emu/keyconfig_pair_has_key.py` writes a random 114-record table per case
plus a guard record at `0x7a7404`, calls the function with a random pair and compares
the answer against a model computed from that table. It checks the answer, the
preserved ESI/EBX/EDI/EBP/EDX, ECX carrying the same answer out, `ESP` after
the plain `RET` and the stop at `RET_MAGIC`. Run it as `cd tools/emu && .venv/bin/python
keyconfig_pair_has_key.py --exe <game.exe> --mutation-check`: `ok: 32 cases for
FUN_00469d90 keyconfig_pair_has_key` with 12 `caught` lines and `mutants ok`,
and the same 12 at `--count 1` (`ok: 10 cases`). The mutants
`key_none_counts_as_bound`, `keep_scanning_past_a_bound_miss` and
`slot_ignored_for_the_answer` bend what counts as an answer; `returns_the_key`
hands back the key word; `reads_one_record_past_the_end` and `last_record_skipped`
move the scan window; `slot_high_word_ignored` and `function_high_word_ignored`
compare the two dword fields as words; and `no_match_returns_one`,
`bound_returns_zero`, `scan_from_the_second` and `slot_field_offset_wrong`
invert the answer, invert it again, skip record 0 and read the slot from the key
field.

Fixed cases cover a bound hit on record 0, an unbound first match with a bound
record behind it, a pair with no record, a match on record 113, a match only on
the record past the end, a record whose slot differs in its high word, one whose
function differs in its high word, both slots of one function, an unbound pair
with no record behind it, and a pair whose binding sits on the function's other
slot.