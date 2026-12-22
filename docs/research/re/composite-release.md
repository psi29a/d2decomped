# Composite release `FUN_005041b0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x5041b0..0x504268` with Ghidra headless (Disasm, 2026-12-18).
`XrefsTo 0x5041b0` found seven callers (measured 2026-12-18): `FUN_00438ea0` from
two sites (`0x438ebf`, `0x438f10`), `FUN_00439210` (`0x4393b6`),
`screen_state_teardown` `FUN_0043a650` (`0x43a66c`, flag 1 — its row documents
that call in screen-state-teardown.md), `FUN_0043fc20` (`0x43fc77`),
`FUN_004493e0` (`0x449510`), `FUN_004495a0` (`0x4495cf`) and `comp_list_free`
`FUN_00505100` (`0x505119`, node and flag 0 — its row documents that call in
frontier-ring.md). The helper callees were re-traced on the same date to pin
their stack cleanup: `cof_cache_release` `FUN_00503410` (ret 4), the debug free
`FUN_0040b3c0` (ret 8), `CloseFile` `FUN_004faae0`, `composite_unlink_free`
`FUN_00504100` and the assert/report/exit trio (`0x408090`, `0x408a60`,
`FUN_00681e09`). The name below is the one the tracing agent chose.

```sh
cd tools/emu
.venv/bin/python composite_release.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005041b0` | `composite_release` | Stack (composite, unlink flag; `ret 8`): the incoming ECX slot becomes storage for the holder pointer. A null composite is fatal at line 0x877 through the assert trio; otherwise holder = `+0xb8`, also fatal when null (line 0x87b), then each 8-byte node of the chain at `[holder]` gets `cof_cache_release(node[0], 1)` and the debug free with line 0x883 (`next` read before both); `[holder]` is zeroed, the holder block freed with line 0x889; a handle word at `+0xbc` closes through `CloseFile` and the field zeroes; the composite goes to `composite_unlink_free` when the flag is non-zero. `+0xb8` keeps pointing at the freed holder (measured: nothing zeroes it here). Callers `FUN_00438ea0`, `FUN_00439210`, `screen_state_teardown`, `FUN_0043fc20`, `FUN_004493e0`, `FUN_004495a0`, `comp_list_free` | no counterpart: d2d has no Battle.net chat screen (src-frontier.md) |

## The disassembly

```text
005041b0 PUSH EBP / 005041b3 PUSH ECX / 005041b4 PUSH ESI   ; the ECX slot is reused as a local
005041b5 MOV ESI,[EBP+0x8]      ; the composite
005041ba JNZ 005041db           ; null -> the first fatal path
005041bc PUSH 0x877 / 005041c1 CALL 00408090 / 005041c6 PUSH EAX
005041c7 PUSH 0x6cc837 / 005041cc CALL 00408a60 / 005041d1 ADD ESP,0xc
005041d4 PUSH -0x1 / 005041d6 CALL 00681e09                 ; the real exit does not return here
005041db MOV ECX,[ESI+0xb8]     ; the COF list holder
005041e3 MOV [EBP-0x4],ECX      ; stored into the pushed ECX slot
005041e6 JNZ 005041ef           ; null -> second fatal path (line 0x87b via a JMP back to 0041c1)
005041ef PUSH EDI / 005041f0 MOV EDI,[ECX]   ; the chain head; a null head skips the walk (JZ 004223)
005041f7 MOV ESI,[EDI]          ; the cache entry pointer
005041f9 MOV EBX,[EDI+0x4]      ; next, read before either call below
005041fc PUSH 0x1 / 005041fe CALL 00503410   ; cof_cache_release(entry, flag 1)
00504203 PUSH 0 / 00504205 PUSH 0x883 / 0050420a MOV EDX,0x6dcc20 / 0050420f MOV ECX,EDI
00504211 CALL 0040b3c0          ; debug free of the node (line 0x883)
0050421a JNZ 005041f7           ; on to the next node
0050421c MOV ESI,[EBP+0x8] / 0050421f MOV ECX,[EBP-0x4]   ; composite and holder back from the locals
00504223 PUSH 0 / 00504225 PUSH 0x889 / 0050422a MOV EDX,0x6dcc20
0050422f MOV [ECX],0            ; the holder head cleared (dangling +0xb8 keeps it)
00504235 CALL 0040b3c0          ; debug free of the holder block (line 0x889)
0050423a MOV ECX,[ESI+0xbc] / 00504242 POP EDI / 00504243 JZ 00504254   ; no handle -> skip the close
00504245 CALL 004faae0          ; CloseFile(handle in ECX)
0050424a MOV [ESI+0xbc],0       ; the field zeroes
00504254 CMP [EBP+0xc],0 / 00504258 JZ 00504261   ; unlink flag word
0050425a MOV ECX,ESI / 0050425c CALL 00504100     ; composite_unlink_free(comp)
00504261 POP ESI / 00504262 MOV ESP,EBP / 00504264 POP EBP / 00504265 RET 8
```

## What it does

The teardown walks the composite's COF list holder at `+0xb8`, which is an
8-byte node chain built by `composite_cof_get` (its row in src-frontier.md).
Each node releases its cache entry first (`cof_cache_release` with flag 1, so a
last reference frees the COF), then frees the node block itself through the
debug free at line 0x883 of `D2Comp.cpp`; the next pointer is read before either
call. When the chain head is null the walk is skipped and only the holder block
goes to the same debug free, this time at line 0x889 — and `[holder]` is zeroed
before that free. The composite's `+0xb8` field still points at the freed holder
afterwards; nothing in this function zeroes it (measured against memory: the
field keeps its value), so a second visit would dereference freed memory — the
callers are what keep it one-shot. A non-zero word at `+0xbc` is treated as an
open file handle and goes through `CloseFile` before being cleared, and a
non-zero unlink flag hands the composite to `composite_unlink_free`, which takes
it out of the `DAT_0087e838` list. The two fatal paths share one call site: the
null holder jumps back into the assert block at line 0x87b's push, so both
report pairs carry the same return address `0x5041c6`.

## Oracle

`tools/emu/composite_release.py` hooks the eight callees above with stand-ins
that record their arguments and leave memory alone; the assert helper hands back
its `[ESP]` like the real `MOV EAX,[ESP]; RET`, so the report pair is observed
carrying `(0x6cc837, 0x5041c6)` on both fatal paths, and the fatal exit records
its `-1` then diverts to the harness return marker (a stand-in that merely
returned would fall into the null-list re-check and loop). The model replays the
disassembly over a dict world laid out at the same addresses as the real graph,
computes each event list and both field writes before the call, then compares
the recorded events as exact tuples, predicts the `+0xb8`/`+0xbc` writes in both
directions, checks the other watched words keep their seeded values, and
verifies ESP after the `ret 8` plus a kept ESI.

Five fixed cases cover a two-node chain with a file and unlink, a single node
without either, an empty holder that still closes the file, the null composite
and the null list field; random cases re-roll the same five inputs. Nine planted
defects are checked — `flag_zeroed_on_release`, `node_line_id_shifted`,
`frees_holder_first`, `holder_head_not_cleared`, `closes_null_file_too`,
`file_field_not_zeroed`, `unlink_on_zero_flag`, `fatal_line_ids_swapped` and
`holder_free_dropped` — each diverging on a fixed case (the self-check proves
it) and caught at the default count and at `--count 1`.

## The unlink helper `FUN_00504100`

`composite_unlink_free` takes one composite out of the `DAT_0087e838` list. Its own
body (`Disasm 00504100..00504170`, 2026-12-22) has no stack word and ends on a bare
`RET`; `XrefsTo 0x504100` lists the one call at `0x50425c`, the site above. It reads
previous from `+0xc8` and next from `+0xc4`, and a zero previous takes the head path,
where `DAT_0087e838` receives next — including when next is 0 too, which clears the
list; past that a nonzero next gets previous into its `+0xc8`. A nonzero previous
leaves the head alone: a zero next writes 0 into the previous one's `+0xc4`, and two
nonzero links splice the neighbours together. Each of the four paths ends at the debug
free with the composite in `ECX`, `0x6dcc20` in `EDX`, line `0x85a` as its first stack
word, and a second word that is 0 by construction — the other link on two paths, a
literal 0 on the other two. `FUN_0040b3c0` pops those two words with its own `RET 0x8`,
which this function does not repeat.

`tools/emu/composite_unlink_free.py` runs it over four fake composites whose pattern
differs per byte, watches the head word and each block at the moment of the free so
the store is seen before or after it, and compares the free's arguments, the registers
it leaves, `ESP` and the block images afterwards:

```sh
cd tools/emu && .venv/bin/python composite_unlink_free.py --exe /path/to/game.exe --mutation-check
```

Four fixed cases cover an interior splice, a head with a next, a head without one and
a last entry; random cases re-roll the shape and the two blocks. Twelve planted defects
are checked — `head_is_not_updated`, `the_head_store_comes_after_the_free`,
`next_previous_is_not_linked`, `previous_next_is_not_linked`,
`middle_next_previous_is_not_linked`, `the_tail_path_keeps_its_previous_link`,
`the_head_store_waits_for_a_next`, `the_line_word_is_one_higher`,
`the_tag_pointer_is_another_word`, `the_pushed_word_is_the_composite`,
`the_gate_reads_the_other_field` and `the_links_come_from_the_swapped_offsets` — each
diverging on a fixed case (the self-check proves it) and caught at the default count and
at `--count 1`.
