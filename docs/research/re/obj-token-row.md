# The object token row getter (`FUN_0065b570`) — game.exe 1.14d

`FUN_0065b570(class, kind)` - two stack words, `ret 8` - picks a row of the
merged objtype/objmode token tables, the object counterpart of
`plr_token_row` (`FUN_0065b480`, datatbls.md:825) and `monmode_row`
(`FUN_0065b500`). compcode.md documents it as "Object: FUN_0065b570(class,
0) / (mode, 1), resolves on each call with unit type 2" and gfx.md lists it
as the object-mode token the type-token cache `FUN_004da790` stores; this
note records the exact trace and its oracle.

## The call sites

Four xrefs (`XrefsTo 0065b570`, measured 2026-12-26): the COF name resolver
`FUN_0064f5b0` (compcode.md "The COF name") at `0x64f5dc` and `0x64f5ed`,
the token-cache init `gfx_type_tokens_init` (`FUN_004da790`) at `0x4da863`
and `cof_base_token` (`FUN_004daa00`) at `0x4daa17`.

## The function

```
0065b570  PUSH EBP / MOV EBP,ESP
0065b573  MOV EAX,[EBP + 0x8]           ; class
0065b576  CMP EAX,[0x0096d4c8]          ; the merged count
0065b57c  JC 0x0065b584                 ; unsigned: in range continues
0065b57e  XOR EAX,EAX                   ; answer 0 (also every kind above 1)
0065b580  POP EBP / RET 0x8
0065b584  MOV ECX,[EBP + 0xc]           ; kind
0065b587  SUB ECX,0x0 / JZ 0x0065b5bd   ; kind 0 reads ObjTypeMode
0065b58c  SUB ECX,0x1 / JNZ 0x0065b57e  ; kind 1 reads ObjMode; else 0
0065b591  MOV ECX,[0x0096d4d4]
0065b597  IMUL EAX,EAX,0x34 / ADD EAX,ECX
0065b59c  JNZ 0x0065b580                ; the row pointer is the answer
0065b59e  PUSH 0x13c                    ; TokTbls.cpp line, kind 1's miss
0065b5a3  CALL 0x00408090
0065b5a8  PUSH EAX / PUSH 0x6cc837
0065b5ae  CALL 0x00408a60               ; fatal error halt
0065b5b3  ADD ESP,0xc
0065b5b6  PUSH -0x1 / CALL 0x00681e09   ; exit(-1)
0065b5bd  MOV EDX,[0x0096d4d0]          ; kind 0: class * 0x34 + ObjTypeMode
0065b5c3  IMUL EAX,EAX,0x34 / ADD EAX,EDX
0065b5c8  JNZ 0x0065b580
0065b5ca  PUSH 0x139                    ; kind 0's miss line
0065b5cf  JMP 0x0065b5a3
```

The tables are the merged block `TXT_AllocTxt_objtype_objmode` stores
(tok_merge.py, TokTbls.cpp line 0x94): count `0x96d4c8`, ObjTypeMode
`0x96d4d0` (kind 0) and ObjMode `0x96d4d4` (kind 1), records of `0x34`
bytes. The count compare is unsigned, so any class at or above it — a huge
dword included — answers 0 before either table is read; kinds above 1 take
the same answer with nothing run. No row content is read: the answer is the
computed row address itself, `base + class * 0x34`. A computed address of
zero (a null table base with class 0) is fatal at TokTbls.cpp line `0x139`
(kind 0) or `0x13c` (kind 1): the line through `FUN_00408090`, then
`FUN_00408a60` with the empty string at `0x6cc837` and the line hook's
answer pushed to it, then `FUN_00681e09(-1)`. Stock exit does not return;
under a hook that answers, the code falls through into the kind-0 block, so
the answer becomes (exit hook's answer) × 0x34 + ObjTypeMode. EBP is saved
and restored.

## Oracle

`tools/emu/obj_token_row.py` runs `FUN_0065b570` as game.exe wrote it; only
the diagnostic trio is hooked. Every case pre-plants the count and both
table bases into sentinel-filled blocks, then compares the answer in EAX,
the ordered diagnostic log, EBP, the stack pointer and both blocks byte for
byte. Fixed cases cover both kinds' happy paths, an unsigned out-of-range
class, kind 2, and a zero-row fatal for each kind including its
fall-through answer; random cases re-roll them. `--mutation-check` plants
six defects in the model (`the_count_gate_is_signed`,
`the_kind_bases_are_swapped`, `the_row_stride_moves`,
`the_zero_row_is_not_fatal`, `the_kind_1_line_moves`,
`the_kind_gate_accepts_anything`). Verified 2026-12-26: 300 cases at the
default count, and `--mutation-check` at the default count and at
`--count 1` on seeds 777 and 4242, every mutant caught by a fixed case.
No MPQs are read.