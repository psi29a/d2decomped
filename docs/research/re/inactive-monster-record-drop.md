# SOURCE: the inactive monster record drop — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `00541c50`, described
in `collision.md` batch 28 as the teardown half of the inactive monster lists
and cited by `inactive-unit-remove.md:112`. Read from the disassembly of the
function, its three callees and its one call site; run by
`tools/emu/inactive_monster_record_drop.py` (`--mutation-check`). Re-check with:

```sh
H="${GHIDRA_INSTALL_DIR:+$GHIDRA_INSTALL_DIR/support/analyzeHeadless}"
"$H" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
  -scriptPath tools/ghidra/scripts -postScript Disasm 0x541c50 0x541cca /tmp/bk824-d.txt
"$H" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
  -scriptPath tools/ghidra/scripts -postScript XrefsTo 0x541c50 /tmp/bk824-x.txt
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00541c50` | `inactive_monster_record_drop` | no stack words, plain `ret`: AL the act, EDI the game block, BX the class id. Reads the act's list head at `[EDI + (AL & 0xff) * 4 + 0xd8]`; a null head returns before the `PUSH ESI`, so ESP is untouched. Otherwise it pushes ESI, walks the nodes through +0x14 and in each node its monster chain at +0xc through record +0x58. The first record whose +8 equals the zero-extended BX is unlinked — the node's +0xc when it is the head, the previous record's +0x58 otherwise — then `ai_minions_free_nodes` (0x58f350) takes the game and the record's +0x20, `FUN_00666130` takes the pool at `[EDI+0x1c]` and the record's +0x24 when that word is non-zero, and the free wrapper (0x40b480, `RET 0xc`) takes the pool, the record, the literal 0x6e0bc8 and line 0x8c. One record leaves per call | no counterpart: `collision.md` batch 28 records no port |

## The disassembly

```text
00541c50  MOVZX EAX,AL / MOV EAX,[EDI+EAX*4+0xd8] ; the act's list head
00541c5a  TEST EAX,EAX / JZ 0x541cca              ; a null head returns before PUSH ESI
00541c5e  PUSH ESI
00541c60  MOV ESI,[EAX+0xc]                       ; the node's monster chain
00541c63  XOR ECX,ECX                             ; the previous record
00541c69  MOVZX EDX,BX                            ; the class key, zero-extended
00541c70  CMP [ESI+8],EDX / JZ 0x541c87           ; the record's class word
00541c75  MOV ECX,ESI / MOV ESI,[ESI+0x58] / TEST ESI,ESI / JNZ 0x541c70
00541c7e  MOV EAX,[EAX+0x14] / TEST EAX,EAX / JNZ 0x541c60 ; the next node
00541c85  POP ESI / RET                           ; a walked miss answers 0
00541c87  CMP ESI,[EAX+0xc] / JNZ 0x541c94        ; the head, or a record inside the chain
00541c8c  MOV ECX,[ESI+0x58] / MOV [EAX+0xc],ECX / JMP 0x541c9a
00541c94  MOV EDX,[ESI+0x58] / MOV [ECX+0x58],EDX
00541c9a  MOV EDX,[ESI+0x20] / MOV ECX,EDI / CALL 0x58f350 ; ai_minions_free_nodes
00541ca4  MOV EDX,[ESI+0x24] / TEST EDX,EDX / JZ 0x541cb3
00541cab  MOV ECX,[EDI+0x1c] / CALL 0x666130      ; the preset block, when there is one
00541cb3  MOV ECX,[EDI+0x1c] / PUSH 0 / PUSH 0x8c / PUSH 0x6e0bc8
00541cc2  MOV EDX,ESI / CALL 0x40b480             ; the free wrapper, line 0x8c
00541cc9  POP ESI / RET
```

The record is 0x5c bytes: +8 the class word, +0x20 the minion list, +0x24 the
preset block and +0x58 the next record. `collision.md` batch 28 gives the same
layout and notes that the sibling walker `FUN_00541cd0` leaves the node's head
pointer holding the freed record; this function writes that slot.

## The callers

`XrefsTo 0x541c50` on 2026-12-22 gives one site: `0x543160` in
`inactive_unit_remove` (`FUN_00543140`), which reaches it for unit type 1 with
AL the act byte, EDI the game and BX the class id off its own stack arguments.
`inactive-unit-remove.md` traces that caller and hooks this function as a
recorder, so the drop's own logic was not claimed there.

## The oracle

`tools/emu/inactive_monster_record_drop.py` hooks `ai_minions_free_nodes`,
`FUN_00666130` and the free wrapper, recording their arguments and the three
words the wrapper is pushed with. Fixed cases cover a null head, an empty chain,
a miss, a head match, two mid-chain matches at different depths, a match in a
second node and a class id carrying bits above the word; random cases re-roll
the shapes. The model claims the queued calls, the three fake blocks after the
unlink, the frame sentinels below and above the entry ESP, ESP, and the seven
registers the `ret` keeps — including the values a walked miss leaves in ECX and
EDX, which the function's own code does not set.

`--mutation-check` plants one defect per run: `act_index_is_full_eax`,
`table_offset_is_dc`, `chain_offset_is_10`, `node_next_offset_is_10`,
`record_next_offset_is_30`, `class_offset_is_c`, `class_key_not_masked`,
`null_head_pushes_esi`, `head_unlink_writes_prev`, `unlink_skipped`,
`prev_starts_at_the_node`, `minions_call_skipped`, `minions_edx_is_preset`,
`preset_call_when_empty`, `preset_ecx_is_game`, `free_line_is_324`,
`free_edx_is_next` and `esi_not_popped`. Each is caught by a fixed case, so
`--count 1` catches them too.