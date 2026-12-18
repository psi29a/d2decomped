# SOURCE: unit room member check — game.exe 1.14d

Row `0064bf60` (218 bytes) of `build/gaps/functions.tsv` carried status
`cited` on 2026-12-18 (`python3 tools/gaps.py`): module and file columns
blank in the table, one caller, six callees, one ported caller. The cites
are collision.md:3 (the `.\COLLISN\Collisn.cpp` range `0x64c000..0x64f800`)
and collision.md:1206 (the "Add to the room's list, `FUN_0064c350`" bullet,
which describes `FUN_0064c2c0` failing on `FUN_0064bf60(1)`). The queue
item that brought it here is BK746. The oracle is
`tools/emu/unit_room_member_check.py`. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x64bf60 0x64c03a /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0064bf60` | `unit_room_member_check` | 218 bytes, EDI the unit, ESI the room, one stack word (`RET 4`): the room rect copy `FUN_00619730` runs into a dead local; the unit's position comes from the path at unit +0x2c — `path_get_x`/`path_get_y`, the zero-extended words at +2/+6, for the types outside 2, 4 and 5 (0 and 0 for a null path), the unchecked dwords at +0xc/+0x10 for those three types — gated signed into the room rect at room +0x4c..+0x58 (a 0 room or a position outside: the internal error 0x2e); then the room's unit list (head room +0x74, next +0xe8) is walked: 1 when the unit is absent, 0 when it is present and the stack word is 0, present with a nonzero stack word the internal error 0x3c. `XrefsTo 0x64bf60` on 2026-12-18 lists one call site, `FUN_0064c2c0` at 0x64c2f5. `tools/emu/unit_room_member_check.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md). d2d keeps
its room-list order in its own `UnitFiling` map
(apps/d2d/session/unit_filing.hpp), so there is nothing here to diff. The
name follows the family around it: `room_has_unit` (`FUN_0064c260`,
names.tsv:3582) answers 1 when the unit is on the room's list with no rect
gate, this one answers the complement after the gate.

## `FUN_0064bf60` (`unit_room_member_check`)

218 bytes, `0x64bf60..0x64c039`, head bytes `55 8b ec 83 ec 20 53 8d 45 e0
50 56 e8 bf d7 fc ff 8b 07 83 f8 02 74 1f 83 f8 03 7e 05 83 f8 05 7e 15`
(read from the PE image at the file offset of `0x64bf60`, 2026-12-18):

```
0064bf60  PUSH EBP / MOV EBP,ESP / SUB ESP,0x20 / PUSH EBX
0064bf67  LEA EAX,[EBP-0x20] / PUSH EAX / PUSH ESI / CALL 0x619730
0064bf71  MOV EAX,[EDI] / CMP EAX,2 / JZ 0x64bf97
0064bf78  CMP EAX,3 / JLE 0x64bf82
0064bf7d  CMP EAX,5 / JLE 0x64bf97        ; types 2, 4, 5: the static fields
0064bf82  MOV EAX,[EDI+0x2c] / TEST EAX,EAX / JZ 0x64bf93
0064bf89  PUSH EAX / CALL 0x6488c0        ; path_get_x: the word at path +2
0064bf97  MOV ECX,[EDI+0x2c] / MOV EBX,[ECX+0xc]   ; static x, no null test
0064bf9d..0064bfc4 ; the same split for y: path_get_y (FUN_00648900, the
          ; word at path +6) or the dword at +0x10; a null path on the
          ; normal side answers 0 and 0
0064bfc7  TEST ESI,ESI / JZ 0x64c036      ; a 0 room: internal error 0x2e
0064bfcb..0064bfea ; the gate: room +0x4c/+0x50 the x/y origin, +0x54/+0x58
          ; the width/height; x and y compare signed (JL/JGE) against the
          ; origin and against the wrapped origin+size sum; outside: 0x2e
0064bfec  MOV EAX,[ESI+0x74] / TEST EAX,EAX / JZ 0x64c001
0064bff3  CMP EDI,EAX / JZ 0x64c00c       ; the walk: next at +0xe8
0064c001  MOV EAX,1 / epilogue / RET 0x4  ; absent: 1
0064c00c  CMP dword [EBP+0x8],0 / JNZ 0x64c01a
0064c012  XOR EAX,EAX / epilogue / RET 0x4 ; present, stack word 0: 0
0064c01a  PUSH 0x3c / CALL 0x408090 ...   ; present, stack word nonzero: 0x3c
0064c036  PUSH 0x2e / JMP 0x64c01c        ; the gate failure: 0x2e
```

The rect copy `FUN_00619730` (ret 8) writes the eight dwords at room +0x4c
into the caller's buffer — a 0 room zeroes it (bugs.md:120 names room
`+0x4c` as the rect's x, y, w, h) — and this function leaves that buffer
unread, so the call decides nothing here; the oracle hooks it as a
recorder. The static +0xc/+0x10 reads for types 2, 4 and 5 are the fields
`unit_room_pos_query_61acd0` reads unchecked (names.tsv:640); the path
words are `path_get_x`/`path_get_y` (names.tsv:3545, names.tsv:3546, the
null-path internal errors at lines 0x692/0x69d that this function's null
test keeps out of reach). The list is the room's unit list: head at room
+0x74, next at +0xe8 — the walk `room_unit_list_sort` (names.tsv:3579) and
`room_has_unit` (names.tsv:3582) run, and `automap_room_list_passes`
(names.tsv:600) describes the same +0x74/+0xe8 shape.

Both fatal paths run the abort trio: the code pushed (0x2e through
`0x64c036`, 0x3c through `0x64c01a`), `FUN_00408090` (which hands back its
call site `0x64c021`), `FUN_00408a60` with `DAT_006cc837` (the empty
string; runtime-support.md "The internal-error path", cited from
character-save-read.md:14), then `FUN_00681e09(-1)`. The stack word
therefore only ever rides the `address` entry; the exit itself takes -1.

## Callers

`XrefsTo 0x64bf60` on 2026-12-18 lists one call site: `FUN_0064c2c0` at
0x64c2f5 (no names.tsv row; collision.md:1206 describes it — it asserts a
non-null unit (line 0x48) and room (0x49), fails (lines 0x52, 0x57) when
`FUN_0064bf60(1)` or `FUN_00619f60()` gives nothing, pushes the unit on
the list `FUN_00619f60` returns (the old head goes to unit +0xe8), runs
`FUN_0064c040(unit)`, and for a player (type 0) or a monster with
`FUN_006259b0` = 2 calls `FUN_00619ee0(room)`). The caller
`unit_link_in` (`FUN_0064c350`, names.tsv:3583) passes `FUN_0064c2c0`
its stack word 1, and with a nonzero stack word an already-listed unit
takes the internal-error path, so the caller's 0x52 branch is unreachable
from this call. collision.md:1206 lists `unit_link_in`'s callers
(`FUN_00463bc0`, `FUN_00465fd0`, `FUN_004bc720`, `FUN_004c1910`,
`FUN_00554850`, `FUN_00649d00`).

## Reproducing

```
cd tools/emu && .venv/bin/python unit_room_member_check.py --exe /path/to/game.exe --mutation-check
```

40 cases and 22 planted defects, 12 of the cases fixed: a normal type
(3) absent from an empty list, the unit at the list head queried and
strict, the unit second in a two-node chain, a null path at the rect
origin, type 2 reading its static fields, type 6 reading its path words,
x below the rect origin, x at the upper edge, y below the rect origin, a
null room, and a negative rect origin under a static position. The oracle
plants the unit, the room, the path record and up to two foreign list
nodes at fixed heap addresses, hooks the rect copy and the abort trio as
recorders, runs `path_get_x`/`path_get_y` as game.exe's own code, and
claims the ordered call log, the EAX (1 or 0) or the fatal code, and the
watched words the function leaves alone.