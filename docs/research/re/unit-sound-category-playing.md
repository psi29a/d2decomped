# SOURCE: unit sound category playing — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited` on 2026-12-17
(`python3 tools/gaps.py`): `004ca900` (143 bytes, eight callers, seven of
them ported per the gaps row) — collision.md "The unit's own list of playing
sounds: `FUN_004ca900` / `FUN_004caa10` (batch 8)" describes it,
skill-functions.md and unit-sounds.md cite call sites of it, but it had no
oracle of its own. The queue item that brought it here is BK729. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x4ca900 0x4ca990 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004ca900` | `unit_sound_category_playing` | 143 bytes, seven callees, plain `RET`: the unit arrives in ECX and the sound-category index in EDX; a null unit is fatal (message id `0xc47`); the sound-enabled getter `FUN_004df880` (`DAT_007c8c78`) answering 0 ends the call with 0; otherwise `sound_group_first_row` (`FUN_00481890`) reads the index's group first row, `table_8e_byte_61` (`FUN_004818c0`) reads that row's count byte, and the list at `[unit+0x78]` (data at node `+0`, next at node `+4`) is walked: each node's data is resolved through `FUN_004b9ca0` and the first resolved value falling in the signed range `[first_row, first_row + count)` — the sum wrapping — wins and that node's data is the answer; an empty or exhausted list answers 0. `XrefsTo 0x4ca900` on 2026-12-17 lists nine calls in eight functions, `FUN_004cb460` twice. `tools/emu/unit_sound_category_playing.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md).

## `FUN_004ca900` (`unit_sound_category_playing`)

143 bytes, `0x4ca900..0x4ca98e`, `55 8b ec 51 56 8b f1 85 f6 57 8b fa 75 1f
68 47 0c 00 00 e8 78 d7 f3 ff 50 68 37 c8 6c 00 e8 3d …` (`DumpBytes
0x4ca900 0x4ca98f 0x20 /tmp/bk729-b.txt`):

```
004ca900  PUSH EBP
004ca901  MOV EBP,ESP
004ca903  PUSH ECX                       ; the unit, saved
004ca904  PUSH ESI
004ca905  MOV ESI,ECX                    ; ESI = the unit
004ca907  TEST ESI,ESI
004ca909  PUSH EDI
004ca90a  MOV EDI,EDX                    ; EDI = the sound-category index
004ca90c  JNZ 0x004ca92d                 ; a unit goes on
004ca90e  PUSH 0xc47                     ; a null unit is fatal
004ca913  CALL 0x00408090
004ca918  PUSH EAX
004ca919  PUSH 0x6cc837
004ca91e  CALL 0x00408a60
004ca923  ADD ESP,0xc
004ca926  PUSH -0x1
004ca928  CALL 0x00681e09                ; exit(-1); the oracle skips this path
004ca92d  CALL 0x004df880                ; the sound-enabled getter: EAX = [0x7c8c78]
004ca932  TEST EAX,EAX
004ca934  JNZ 0x004ca93c
004ca936  POP EDI                        ; sound off: the answer is 0
004ca937  POP ESI
004ca938  MOV ESP,EBP
004ca93a  POP EBP
004ca93b  RET
004ca93c  PUSH EBX
004ca93d  MOV ECX,EDI                    ; the category index
004ca93f  CALL 0x00481890                ; sound_group_first_row(index)
004ca944  MOV EDI,EAX                    ; EDI = first_row
004ca946  MOV ECX,EDI
004ca948  CALL 0x004818c0                ; table_8e_byte_61(first_row)
004ca94d  MOV ESI,dword ptr [ESI + 0x78] ; the unit's playing-sound list head
004ca950  TEST ESI,ESI
004ca952  MOVZX EAX,AL                   ; only AL: the count byte
004ca955  MOV dword ptr [EBP + -0x4],EAX
004ca958  JZ 0x004ca97d                  ; an empty list answers 0
004ca95a  LEA EBX,[EBX]
004ca960  MOV EBX,dword ptr [ESI]        ; the node's data
004ca962  MOV ECX,EBX
004ca964  CALL 0x004b9ca0                ; resolve: the playing-sound list slot
004ca969  CMP EAX,EDI                    ; the resolved value vs first_row
004ca96b  JL 0x004ca976                  ; below the row: the next node
004ca96d  MOV ECX,dword ptr [EBP + -0x4] ; the count byte
004ca970  ADD ECX,EDI                    ; high = first_row + count, 32-bit wrap
004ca972  CMP EAX,ECX
004ca974  JL 0x004ca986                  ; inside: the node's data is the answer
004ca976  MOV ESI,dword ptr [ESI + 0x4]  ; the next node
004ca979  TEST ESI,ESI
004ca97b  JNZ 0x004ca960
004ca97d  POP EBX                        ; exhausted: the answer is 0
004ca97e  POP EDI
004ca97f  XOR EAX,EAX
004ca981  POP ESI
004ca982  MOV ESP,EBP
004ca984  POP EBP
004ca985  RET
004ca986  MOV EAX,EBX                    ; the match: the node's data
004ca988  POP EBX
004ca989  POP EDI
004ca98a  POP ESI
004ca98b  MOV ESP,EBP
004ca98d  POP EBP
004ca98e  RET
```

The code at `0x4ca990` belongs to the next function, which opens with its own
null-unit fatal check (message id `0xc63`).

## The fatal check and the enabled gate

A null unit runs the fatal path — `0x408090` with id `0xc47`, then `0x408a60`
and `exit(-1)` — which collision.md's batch-8 bullet describes and the oracle
does not exercise, as its sibling oracle
`tools/emu/unit_sound_nodes_stop.py` (for `FUN_004caa10`, same fatal shape
with id `0xc2c`) also skips it. With a unit, `FUN_004df880` runs first: the
disassembly at `0x4df880` is `MOV EAX,[0x7c8c78]; RET`, the flag
`sound_state_enabled` (`FUN_004df980`) also reads per unnamed-frontier.md. A
zero answer ends the call with EAX 0 — sound off, nothing already playing —
through an epilogue that pops EDI and ESI but skips the `PUSH EBX`, leaving
ECX holding the unit.

## The row pair and the walk

The enabled path pushes EBX, then reads the two table values:
`sound_group_first_row` (`FUN_00481890`, the dword at `[DAT_007bc9a0 +
index*0x8e + 0x60]` per names.tsv) for the group's first row into EDI, and
`table_8e_byte_61` (`FUN_004818c0`, byte `+0x61` at stride 142 per names.tsv)
with that row as its index, of which only AL counts (`MOVZX EAX,AL` at
`0x4ca952`). collision.md's bullet phrases the pair as reads of the index's
own row and the range as `[EDX, EDX + count)`; the disassembly bases the low
bound on the `FUN_00481890` result and calls `FUN_004818c0` with that result,
so the high bound is the first row plus the count byte. The names.tsv rows
above match the disassembly.

Then the list head at `[unit+0x78]` is loaded; an empty head answers 0 with
ECX still holding `first_row` (the `MOV ECX,EDI` before the count-byte call
survives it). Otherwise each node gives its data (`[node]`), the data is
resolved through `FUN_004b9ca0` (the global playing-sound list `DAT_007c5458`
walk, per collision.md), and the signed pair of compares tests the resolved
value: below `first_row` the node is skipped, at or above it the value is
compared against `first_row + count` (the `ADD ECX,EDI` at `0x4ca970`, 32-bit
wrapping) and a value below that bound makes the node's data the answer. A
node that fails either compare advances through `[node+4]`; a clear next ends
the walk with 0.

## The registers at the RET

EAX is the matched node's data, or 0 on the disabled, empty and exhausted
paths. ECX is the unit on the disabled path, `first_row` on the empty-list
path, the high bound `first_row + count` on the find (the `ADD` at `0x4ca970`
ran there), and on an exhausted walk the high bound when the last node passed
the first compare, else that node's data (the `MOV ECX,EBX` at `0x4ca962`
survives the hooked resolver, which leaves ECX alone). EBX, ESI, EDI and EBP
are the entry values on the enabled paths — pushed and popped — and on the
disabled path EBX is untouched. Plain `RET`, no stack words.

## The callers

`XrefsTo 0x4ca900` on 2026-12-17 (`/tmp/bk729-x.txt`) lists nine calls in
eight functions. `FUN_004cb460` calls it twice (`0x4cb505`, `0x4cb602`): the
ambient-sound sequencer collision.md's batch-8 section describes, whose d2d
port is cited at collision.md:1455-1456, using the answer to decide whether
to re-trigger. `FUN_004cd540` (`0x4cdb10`) is the TravelSound of unit-sounds.md
"Missiles" (played on the new missile), `FUN_004d2d70` (`0x4d2ffd`) the
HitSound as it strikes. `FUN_004c9320` (`0x4c93da`) is cltdo 45 (Whirlwind)
of skill-functions.md. `skill_flag_and_sound` (`FUN_004c9420`, `0x4c944a`)
runs it with index `0x9e3` per names.tsv, and `unit_despawn_cleanup`
(`FUN_004cd390`, `0x4cd3ce`) in its gated sound-list drop. `FUN_004d90f0`
(`0x4d913e`) is the state remfunc 4 of unit-sounds.md, which stops the
druid_hurricane loop when the function finds it still on the unit.
`FUN_004f1c80` (`0x4f1ce5`) is cltdo 90 of skill-functions.md, the States.txt
hurricane's cltactivefunc, which with a prgsound starts the sound when
nothing is playing and stops it in town.

## Reproducing

```
cd tools/emu && .venv/bin/python unit_sound_category_playing.py --exe /path/to/game.exe --mutation-check
```

40 cases and 21 planted defects, 9 of the cases fixed: an empty list, sound
disabled, one matching node, a node at the low bound, a node at the high
bound followed by one below it, a count above one byte, an index differing
from the first row, two matching nodes and a negative first row with the
count over a byte. The oracle hooks `sound_group_first_row`, the count-byte
read and `FUN_004b9ca0` as recorders and runs the sound-enabled getter
`FUN_004df880` as game.exe's own code. Runs on 2026-12-17: the default count
answers `ok: 40 cases` with 21 mutants caught, and `--count 1` answers
`ok: 9 cases` with the 21 mutants caught.
