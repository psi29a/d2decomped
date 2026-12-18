# SOURCE: monster path repattern — game.exe 1.14d

Row `00649ff0` (230 bytes) of `build/gaps/functions.tsv` carried status
`cited` on 2026-12-18 (`python3 tools/gaps.py`): the module and file
columns empty, two callers, 10 callees, two ported callers. The cites are
client-monster-init.md:18 (twice, the `0x4aeeed..0x4aef04` row),
client-monster-init.md:43 (the `client_monster_init` reading that runs
`FUN_00649ff0(unit, 0)`), collision.md:1152 (the `FUN_00648580` caller
list, which names this function) and tools/emu/client_monster_init.py:27
(the hook table that stubs it); the queue item that brought it here is
BK750, which lists PATH/Path.cpp. The oracle is
`tools/emu/monster_path_repattern.py`. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x649ff0 0x64a0d6 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00649ff0` | `monster_path_repattern` | 230 bytes, two stack words (unit, flag), `RET 8`. A non-zero flag returns at once with the incoming EAX. The unit must be type 1 and its path record at +0x2c must carry the stamp bits `0x8000` at +0x4c, or the call aborts (null unit, wrong type) or returns with EAX the type word. The pattern is `FUN_00648580` (`unit_path_pattern`) on the size from `FUN_00620510`, overridden to 5 for a MonStats class (`FUN_00463860`) of `0x26`, `0x9d`, `0x9e` or `0x13f` inside the count at `[0x744304 + 0xa80]`; it stores at path +0x48 and calls `FUN_00648c30` (`path_restamp_bits`) with the bits `0x100`. With a room (`FUN_00620bb0`) it lifts first (`FUN_00649560`, unit, 1) and stamps last (`FUN_00649400`, whose answer returns); without one the restamp's answer returns. `XrefsTo 0x649ff0` on 2026-12-18 lists two call sites, `FUN_004aedd0` (`client_monster_init`) at 0x4aeedc and `FUN_004aff60` (the client's MonsterMessage) at 0x4affa8, both pushing (unit, 0). `tools/emu/monster_path_repattern.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md). The name
follows the sibling `unit_path_repattern` (`FUN_00649ca0`, names.tsv:3550,
the `UpdateCollisionWidth` of path.md:102): the same lift / store / stamp
shape on the unit's path record, with the gates, the getter-fed size and
the class override this row adds. The stamp bits `0x8000` the gate reads
are the 3 by 3 rectangle `FUN_00649f70` stamps at death
(quests-act1.md:450, names.tsv:3552); the bits `0x100` handed to
`path_restamp_bits` carry no documented meaning beyond the store collision.md:1099
describes.

## `FUN_00649ff0` (`monster_path_repattern`)

230 bytes per the gaps row, `0x649ff0..0x64a0d6`. Head bytes
`55 8b ec 83 7d 0c 00 0f 85 d5 00 00 00 56 8b 75 08 85 f6 74 07 8b 06
83 f8 01 74 1f 68 42 05 00` (read from the PE image at the file offset of
`0x649ff0`, 2026-12-18):

```
00649ff0  PUSH EBP / MOV EBP,ESP
00649ff3  CMP [EBP+0xc],0 / JNZ 0x64a0d2        ; a non-zero flag: out at once
00649ffd  PUSH ESI / MOV ESI,[EBP+0x8]          ; the unit
0064a001  TEST ESI,ESI / JZ 0x64a00c            ; null: the assert
0064a005  MOV EAX,[ESI] / CMP EAX,1 / JZ 0x64a02b
0064a00c  PUSH 0x542 / CALL 0x408090            ; the trio, site 0x64a016
0064a016  PUSH EAX / PUSH 0x6cc837 / CALL 0x408a60
0064a021  ADD ESP,0xc / PUSH -1 / CALL 0x681e09
0064a02b  PUSH EDI / MOV EDI,[ESI+0x2c]         ; the path record
0064a02f  TEST EDI,EDI / JZ 0x64a0d0            ; none: out, EAX the type word
0064a037  CMP [EDI+0x4c],0x8000 / JNZ 0x64a0d0  ; the grid-stamp gate
0064a044  PUSH EBX / PUSH ESI
0064a046  CALL 0x620510                         ; the size: RET 4
0064a04b  PUSH EAX / PUSH ESI
0064a04d  CALL 0x648580                         ; unit_path_pattern(unit, size): RET 8
0064a052  MOV ECX,ESI / MOV EBX,EAX             ; EBX the pattern
0064a056  CALL 0x463860                         ; the MonStats class: ECX the unit, plain RET
0064a05b  TEST EAX,EAX / JL 0x64a08e            ; a negative class keeps the pattern
0064a05f  MOV ECX,[0x744304] / CMP EAX,[ECX+0xa80] / JGE 0x64a08e
0064a06d  CMP EAX,0x9e / JG 0x64a082
0064a074  CMP EAX,0x9d / JGE 0x64a089           ; 0x9d or 0x9e: the override
0064a07b  CMP EAX,0x26 / JZ 0x64a089 / JMP 0x64a08e
0064a082  CMP EAX,0x13f / JNZ 0x64a08e
0064a089  MOV EBX,5
0064a08e  PUSH ESI / CALL 0x620bb0              ; unit_roomtype: RET 4
0064a094  TEST EAX,EAX / JZ 0x64a0be
0064a098  PUSH 1 / PUSH ESI / CALL 0x649560     ; the lift: RET 8
0064a0a0  MOV EDX,[ESI+0x2c]                    ; the record, reloaded
0064a0a3  PUSH 0x100 / PUSH EDI
0064a0a9  MOV [EDX+0x48],EBX                    ; the pattern into +0x48
0064a0ac  CALL 0x648c30                         ; path_restamp_bits(path, 0x100): RET 8
0064a0b1  PUSH ESI / CALL 0x649400              ; unit_stamp_by_type: RET 4, its answer returns
0064a0b7  POP EBX / POP EDI / POP ESI / POP EBP / RET 8
0064a0be  MOV EAX,[ESI+0x2c]
0064a0c1  PUSH 0x100 / PUSH EDI
0064a0c7  MOV [EAX+0x48],EBX
0064a0ca  CALL 0x648c30                         ; its answer returns
0064a0cf  POP EBX / POP EDI / POP ESI / POP EBP / RET 8
0064a0d0  POP EDI / POP ESI / POP EBP
0064a0d2  POP EBP / RET 8
```

The gates run in order: the flag word, the null unit, the type 1 test
(the assert id `0x542` at site `0x64a016` covers a null unit and any
other type), the path record at +0x2c and the stamp bits `0x8000` at
+0x4c — the 3 by 3 corpse rectangle `FUN_00649f70` stamps when
`compositeDeath` is unset (quests-act1.md:450). The two record gates hand
back EAX as the type load at `0x64a005` left it; only the flag gate keeps
the incoming EAX.

The pattern pick is the sibling's pair with the size from the getter:
`FUN_00620510` (the size, the read collision.md:1175 and :1217 give for
the shape words) feeds `FUN_00648580` (`unit_path_pattern`, names.tsv:3543;
its caller list at collision.md:1152 names this function). The class
override reads the MonStats BaseId (`FUN_00463860`, monster-ai.md:801)
through ECX the unit — a plain `RET`, no stack word — and compares it
signed against the count at `[0x744304 + 0xa80]`, the same holder
client-monster-init.md:43 uses for the class range check. The classes
`0x26`, `0x9d`, `0x9e` and `0x13f` override the pattern to 5; the compare
chain tests `0x9e` first, so `0x9d` and `0x9e` take the `JGE` at
`0x64a079` and `0x13f` the one at `0x64a082`.

The pop counts ride the `POP EBX` / `POP EDI` / `POP ESI` / `POP EBP`
balance at `0x64a0b7..0x64a0d3`: `FUN_00620510` `RET 4` over the unit,
`FUN_00648580` `RET 8` over the pair, `FUN_00463860` plain `RET`,
`FUN_00620bb0` `RET 4`, the lift `RET 8` over (unit, 1), the restamp
`RET 8` over (path, bits) and the stamp `RET 4` over the unit. The room
branch lifts before the store and stamps after it, the store targeting
the record reloaded from the unit at `0x64a0a0` (the same pointer the
restamp takes in EDI); the no-room branch stores and restamps alone. The
return is the stamp's answer with a room and the restamp's answer
without.

## Callers

`XrefsTo 0x649ff0` on 2026-12-18 lists two call sites.
`FUN_004aedd0` (`client_monster_init`, names.tsv:1216) at 0x4aeedc is
the row client-monster-init.md:18 covers (`0x4aeeed..0x4aef04`): after
the class and row-index checks, the teardown and the class store, with a
non-null `[unit+0x2c]` (client-monster-init.md:43) it pushes (unit, 0),
then allocates the graphics record and runs `FUN_00626d40`; the answer is
discarded. `tools/emu/client_monster_init.py:391` hooks it as a 2-word
stub (`on_flagged`). `FUN_004aff60` (the client's MonsterMessage,
path.md:103) at 0x4affa8 pushes (unit, 0) when `FUN_00464820` (thiscall,
ECX the unit) answers nonzero and its own second argument, EDI — the word
compared against 8, 9, `0x13`, `0x15` and `0x16` further down — is
neither 8 nor 9; `FUN_004ae210` (`monster_light_apply`, names.tsv:1209)
runs next and the answer is discarded. When `FUN_00464820` answers 0 the
call instead runs `unit_stamp` (`FUN_0064a0e0`, names.tsv:3553) at
0x4aff94.

## Reproducing

```
cd tools/emu && .venv/bin/python monster_path_repattern.py --exe /path/to/game.exe --mutation-check
```

40 cases and 28 planted defects, 12 of the cases fixed: the non-zero flag
(the incoming EAX back), the null unit and the type-0 abort (the trio
logged, the exit raised), the null path record, the room branch with the
`0x26` override (the pattern 5 stored, the stamp's answer returned), the
room branch without an override, the no-room branch (the restamp's answer
returned), a negative class, a class at the MonStats count, the `0x9d`
and `0x13f` overrides, and a class one past the override set. The oracle
plants a 0x40-byte unit and a 0x60-byte path record at fixed heap
addresses, points `0x744304` at a block whose +0xa80 word is the planted
count, hooks the abort trio and the seven callees — each answering a
planted value and popping its own args, the `RET 4` / `RET 8` split and
the plain-`RET` class thiscall proving the counts — and claims the
ordered call log, the EAX (the incoming sentinel on the flag gate, the
type word on the two record gates) and the path record: the pattern word
at +0x48 as the model stored it, the bits at +0x4c and the rest of the
record untouched.