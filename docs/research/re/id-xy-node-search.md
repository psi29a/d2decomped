# FUN_005dd370 — `id_xy_node_search`

A cdecl node walk (ret 0xc) with no callers: XrefsTo for this address turns up nothing, so
nothing dispatches to it. It takes three stack arguments plus an incoming EDX object that must
be non-null; a null one dies through the abort trio with id 0x7a2.

## The disassembly (0x5dd370..0x5dd475)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x5dd373 / 0x5dd377 | `MOV ECX,EDX`, `TEST`, `JNZ` | the incoming object goes to ECX; null aborts with id 0x7a2 (0x5dd379) |
| 0x5dd398 / 0x5dd39f | `MOV EAX,[EBP+0xc]`, `PUSH`, `CALL FUN_00463740` | fastcall with ECX=object, EDX=a1 and the second stack arg pushed; a null answer aborts with id 0x7a4 (0x5dd3a8) |
| 0x5dd3b1 / 0x5dd3bd | `MOV ESI,[EAX+0x74]`, `MOV EDI,[EBP+0x10]` | the record's node head at +0x74 becomes the walk position; the third stack arg is the id target |
| 0x5dd3c2 / 0x5dd3c5 | `CMP EDX,0x1`, `JNZ` | only nodes whose word at +0 is 1 are considered; other kinds skip the whole check and move on (0x5dd458) |
| 0x5dd3cb..0x5dd3ee | `MOV ECX,[ESI+4]`, sign/count branch, `IMUL` by 0x1a8 | id resolution: a negative index stays raw; below the count at `[DAT_00744304 + 0xa80]` it reads base at +0xa78 and multiplies the entry stride 0x1a8 (0x5dd3e2) |
| 0x5dd3f4 / 0x5dd3fa | `MOVSX EAX,word[EAX+2]`, `CMP EAX,EDI` | table entries contribute a sign-extended word at entry+2; raw indices are compared as-is — the resolution must equal the third stack arg or the node is skipped |
| 0x5dd3fc..0x5dd41c | kind re-dispatch on `[ESI]`, rec at +0x2c, `CALL FUN_006488c0` | x comes from path_get_x of the record (zero when the record is null); branches reading rec+0xc for kinds 2 and 4..5 compile but never run here because the kind filter at 0x5dd3c5 admits only word 1 |
| 0x5dd427 / 0x5dd429 | `CMP EAX,[EBP+8]`, kind re-check | x must equal the first stack arg |
| 0x5dd43a..0x5dd453 | rec at +0x2c, `CALL FUN_00648900`, `CMP EAX,[EBP+0xc]` | y from path_get_y of the same record must equal the second stack arg |
| 0x5dd458 / 0x5dd46f | `MOV ESI,[ESI+0xe8]`, node return | nodes chain through +0xe8; an exhausted list answers 0 (0x5dd46c), a passing node is returned as the answer (0x5dd475) |

## The oracle

`tools/emu/id_xy_node_search.py` runs each case against the real code and compares the outcome
(returned node or abort id) plus the `(object, x, y)` log handed to FUN_00463740 with a built
contract: cases construct their own object, record R with a node chain, path records and the
DAT_00744304 block; mode 3's table entry carries a word that differs from its index so the
indirection must run for the match to happen. The accessors run for real (both zero-extend a
word: +2 for x, +6 for y). Cases cover a null object (0x7a2), a null missile result (0x7a4),
two kind-1 nodes where the first carries a negative raw index that fails, the table match with
an off-index word, exhausted walks, a null record whose x/y come out zero, and a generic node
passing every check. Mutants `missile_null_survives`, `id_gate_open`, `no_table_word` and
`y_uses_a3` plant a survivable null missile result, an open id gate that would answer with the
first kind-1 node whose x/y match, a raw-index resolution that ignores the table word and a y
compare against the third argument; each is caught when a generated case shows the mutant's
expectation disagreeing with the real run.

One observation worth carrying into any port: the dispatch after the id match re-compares the
node kind against 2 and 4..5 to pick a different record field (rec+0xc / rec+0x10 instead of
the path accessors), but since only kind-1 nodes reach that point, those branches are compiled
and unreachable through this function's own filters.