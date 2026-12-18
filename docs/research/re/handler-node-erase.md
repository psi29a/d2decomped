# SOURCE: handler node erase — game.exe 1.14d

Row `00426810` (233 bytes) of `build/gaps/functions.tsv` carried status
`cited` on 2026-12-18 (`python3 tools/gaps.py`): the module and file
columns empty, two callers, two callees, two ported callers. The cites are
names.tsv:540 (the `handler_level_pop` row, which says `FUN_004269c0`
calls this function when the top level has no level below), net-join.md:1037
(twice — the `FUN_00451f20` row whose closing words are "What
`FUN_00426210` and `FUN_00426810` do is not read") and
tools/emu/source_cited.py:145 (the hook table that stubs it as the 'clear'
step of the window teardown); the queue item that brought it here is BK751,
which lists SOURCE/SEVT.CPP. The oracle is
`tools/emu/handler_node_erase.py`. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x426810 0x426900 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00426810` | `handler_node_erase` | 233 bytes, two stack words (tag, window), `RET 8`. Under the critical section at `0x77930c` it looks the (tag, window) pair up in the bucket hash at `DAT_00779300`, hands each level of the matched node's +0xc stack to `FUN_00426210` (the level free, source-module.md:65) — unlinking each level from the node head before the call — then unlinks the node from the bucket chain, frees it through `FUN_004053f0`, drops the node count at `DAT_00779308` by one, sets `DAT_007792f8` and returns 1; an absent pair returns 0 with nothing written. `XrefsTo 0x426810` on 2026-12-18 lists five call sites: `FUN_004269c0` at 0x426a27 and `FUN_00420a10` at 0x420a36, 0x420a41, 0x420a4c and 0x420a57. `tools/emu/handler_node_erase.py` runs it | no counterpart |

The **d2d** column is as in [game-frontier.md](game-frontier.md). The name
pairs with `handler_table_unlink` (`FUN_00426720`, names.tsv:354), which
under the same critical section unlinks individual handler records from the
matched node's table: this function erases the pair's node itself, with its
level stack. tools/emu/source_cited.py:145 calls it 'clear'. The hash, the
critical section and the dirty word at `0x7792f8` are the D2Win message
handler registry net-join.md:1024 and :1034 describe, and the callers use
the four window-message tags 0x534d5347 (any message), 0x534d5348 (a
command id), 0x534d5349 (key down) and 0x534d534a (key up) — the kind table
net-join.md:1034 gives.

## `FUN_00426810` (`handler_node_erase`)

233 bytes per the gaps row, `0x426810..0x426888` and `0x426890..0x4268ff`
(the 7-byte padding at `0x426889..0x42688f` excluded from the size). Head bytes
`55 8b ec 57 68 0c 93 77 00 33 ff ff 15 18 c2 6c 00 a1 00 93 77 00 85 c0
0f 84 c0 00 00 00 56 8b` (read from the PE image at the file offset of
`0x426810`, 2026-12-18):

```
00426810  PUSH EBP / MOV EBP,ESP
00426813  PUSH EDI / PUSH 0x77930c
00426819  XOR EDI,EDI
0042681b  CALL [0x6cc218]                      ; EnterCriticalSection
00426821  MOV EAX,[0x779300] / TEST EAX,EAX / JZ 0x4268ee  ; no table: 0
0042682e  PUSH ESI / MOV ESI,[0x779304] / TEST ESI,ESI / JZ 0x4268ed
0042683d  MOV ECX,[EBP+8] / MOV EDX,[EBP+0xc]  ; tag, window
00426843  PUSH EBX / MOV EBX,ECX
00426846  ADD ESI,-1 / XOR EBX,EDX / AND ESI,EBX
0042684d  MOV ESI,[EAX+ESI*4] / TEST ESI,ESI / JZ 0x4268ec  ; empty slot: 0
00426858  CMP [ESI],ECX / JNZ 0x426861 / CMP [ESI+4],EDX / JZ 0x42687c
00426861  MOV ESI,[ESI+0x10] / TEST ESI,ESI / JNZ 0x426858  ; chain walk
00426868  POP EBX / POP ESI / leave / MOV EAX,EDI (0) / RET 8
0042687c  MOV EDI,[ESI+0xc] / TEST EDI,EDI / JZ 0x4268a7    ; level head
00426890  MOV EAX,[EDI+0xc] / MOV [ESI+0xc],EAX
00426896  CALL 0x426210                        ; the level free
0042689b  MOV EDI,[ESI+0xc] / TEST EDI,EDI / JNZ 0x426890
004268a2  MOV EAX,[0x779300]                   ; the table, reloaded
004268a7  MOV ECX,[0x779304] / ADD ECX,-1 / AND ECX,EBX
004268b2  CMP [EAX+ECX*4],0 / LEA EDI,[EAX+ECX*4]
004268b9  MOV EBX,1 / JZ 0x4268e4
004268c0  MOV EAX,[EDI] / CMP EAX,ESI / JNZ 0x4268dc
004268c6  MOV EDX,[EAX+0x10] / PUSH EAX / MOV [EDI],EDX
004268cc  CALL 0x4053f0 / ADD ESP,4            ; the node free
004268d4  SUB [0x779308],EBX                   ; the node count, minus one
004268da  JMP 0x4268df
004268dc  LEA EDI,[EAX+0x10]
004268df  CMP [EDI],0 / JNZ 0x4268c0           ; the walk runs to the chain end
004268e4  MOV [0x7792f8],EBX / MOV EDI,EBX     ; dirty, return 1
004268ec  POP EBX / POP ESI
004268ee  PUSH 0x77930c / CALL [0x6cc214]      ; LeaveCriticalSection
004268f9  MOV EAX,EDI / POP EDI / POP EBP / RET 8
```

The return is 1 exactly when a node matched the pair. That path frees each
level of the node's +0xc stack: `0x426890` reads the level's +0xc (the
level below) and stores it at the node head before the call, so
`FUN_00426210` receives the detached head and the node head ends at 0. It
then recomputes the same bucket index — EBX still holds `tag ^ window` and
the count at `0x779304` is unchanged under the critical section — unlinks
the node from the chain, frees it, drops `DAT_00779308` by one and sets
`DAT_007792f8`. The bucket walk at `0x4268c0` keeps going to the chain end
after the free; no other node can equal the freed pointer, so the remaining
nodes stay untouched. `FUN_004053f0` is the free wrapper names.tsv:1838
describes (it releases through the debug free at `FUN_00412650` with the tag
string `0x6cc824`); `FUN_00426210` is the level free source-module.md:65
reads: it walks the level's bucket array, detaches each handler through
handler +0xc, frees the array (SEVT.CPP line 0x58) and then the level. The
four exits that return 0 — no table, zero bucket count, empty slot, a chain
walk without a match — write nothing: the dirty word and the node count
keep their incoming values. The `TEST`/`JZ` at `0x42687c` and the empty-slot
`JZ` at `0x4268be` are defensive on reachable states: the matched node is
non-null and sits in the slot the same index formula computed.

## Callers

`XrefsTo 0x426810` on 2026-12-18 lists five call sites. `FUN_004269c0` at
0x426a27 is the shutdown-side pair names.tsv:540 describes: under the same
critical section it finds the (tag, window) node, reads the top level's +0xc
(the level below) and — per net-join.md:1037 — when that is 0 it calls this
function with (tag, window) and keeps the answer; otherwise it calls
`FUN_00426210` to pop the top level and makes the lower level the node head
again. source-module.md:52 gives its driver: `FUN_00420320(window)` calls
`FUN_004269c0` for the tags 0x534d5348, 0x534d5349, 0x534d534a and
0x534d5347, in that order. `FUN_00420a10` at 0x420a36, 0x420a41, 0x420a4c
and 0x420a57 is the window teardown: it zeroes `DAT_007792f4` when that
word equals the window in ESI, looks the window up through `FUN_004209e0`
and, when the lookup answers non-null, calls this function four times with
the window and the tags 0x534d5347, 0x534d5348, 0x534d534a and 0x534d5349,
in that order, then erases the lookup result through `FUN_00420970` with ECX
`0x708860` (tools/emu/source_cited.py:145 hooks the sequence as find, four
'clear' calls and erase). net-join.md:1034 records that message 0x82 reaches
`FUN_00420a10`.

## Reproducing

```
cd tools/emu && .venv/bin/python handler_node_erase.py --exe /path/to/game.exe --mutation-check
```

200 cases and 7 planted defects, 12 of the cases fixed: the plain erase with
two levels, a node without levels, a same-tag decoy ahead of the node and
one behind it, the absent key (the dirty word keeps its seeded 7), the empty
slot, the two gates (null table, zero bucket count), three levels with a
decoy on each side, the node between two decoys with an untouched node in
another bucket, the key with `tag ^ window == 8` (the true index 0 and the
off-by-one index 8 differ) and the zero key. The oracle plants a synthetic
bucket array, chains bucket nodes through +0x10, gives the matching node a
LIFO stack of level records, hooks the level free (the record rides EDI) and
the node free (the caller pops its own word) and claims the returned flag,
the dirty word, the node count, the ordered free and level logs, the node's
remaining level head and the bucket chain after the call.