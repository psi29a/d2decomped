# SOURCE: chat queue drain — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited` on 2026-12-17
(`python3 tools/gaps.py`): `0043e3a0` (163 bytes) — bn-poll.md:98 records
"`FUN_0043e3a0` closes the poll", chatdlg.md:45 reads it as the empty of the
text queue into the text box `DAT_0077bd8c`, chatdlg.md:308 gives the
per-node operations (the clear, the coloured line-by-line insert, the two
frees and the scroll), names.tsv:441 lists it after the three tail timers of
`bnet_poll`, and textbox-line-list-clear.md:44 counts it among the callers of
`textbox_line_list_clear`. The queue item that brought it here is BK734.
Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x43e3a0 0x43e443 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043e3a0` | `chat_queue_drain` | 163 bytes, plain `RET`, no arguments. Drains the chat text queue (chatdlg.md:42: the section word `0x77ae28`, the head `DAT_0077bdac`, 0x10-byte nodes of text copy, colour, clear flag and next) one node per critical-section cycle. Per cycle: `EnterCriticalSection` (import slot `0x6cc218`) on `0x77ae28`, the head unlinked under the lock (the node's `+0xc` becomes the head), `LeaveCriticalSection` (slot `0x6cc214`). With a node: a set clear flag at `+8` empties the box `DAT_0077bd8c` through `textbox_line_list_clear` (`FUN_004fb6a0`, names.tsv); the text pointer at `+0`, when set, goes through the line splitter `FUN_0043e1a0` (ECX the box, EBX the colour at `+4`, the stack words the box and 0 — the second word would append a blank line from the empty string at `0x6cc837`), then the text goes to `SMemFree` (`FUN_0040b3c0`, tag `0x6d5460` `.\Src\ChatDlg.cpp`, line `0xc38`, flags 0); the node itself follows at line `0xc39`; then `FUN_004fba30` (ECX the box, EDX 0) scrolls the box to its top (chatdlg.md:308) and the cycle re-enters the lock. Head clear, the three pops and the `RET` end it. `XrefsTo 0x43e3a0` on 2026-12-17 lists one call site, `0x4418e8` in `bnet_poll` (`FUN_00441500`, names.tsv). `tools/emu/chat_queue_drain.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md).

## `FUN_0043e3a0` (`chat_queue_drain`)

163 bytes, `0x43e3a0..0x43e442`, `53 56 57 8b 3d 18 c2 6c 00 8d a4 24 00 00
00 00 68 28 ae 77 00 33 f6 ff d7 a1 ac bd 77 00 85 c0 74 0a 8b f0 8b 40 0c
a3 ac bd 77 00 68 28 ae 77 00 ff 15 14 c2 6c 00 85 f6 74 64 83 7e 08 00 74
0b …` (read from the PE image at the file offset of `0x43e3a0`, 2026-12-17):

```
0043e3a0  PUSH EBX                       ; EBX/ESI/EDI are callee-saved, popped on the way out
0043e3a1  PUSH ESI
0043e3a2  PUSH EDI
0043e3a3  MOV EDI,dword ptr [0x006cc218] ; EDI = EnterCriticalSection (pefile import name)
0043e3a9  LEA ESP,[ESP]                  ; no-op
0043e3b0  PUSH 0x77ae28                  ; the queue's section word (chatdlg.md:42)
0043e3b5  XOR ESI,ESI                    ; ESI = 0: the exit test below
0043e3b7  CALL EDI                       ; EnterCriticalSection(0x77ae28), the callee takes the word
0043e3b9  MOV EAX,[0x0077bdac]           ; EAX = the queue head
0043e3be  TEST EAX,EAX
0043e3c0  JZ 0x0043e3cc                  ; empty: skip the unlink
0043e3c2  MOV ESI,EAX                    ; ESI = the node
0043e3c4  MOV EAX,dword ptr [EAX + 0xc]  ; the node's next
0043e3c7  MOV [0x0077bdac],EAX           ; the head moves under the lock
0043e3cc  PUSH 0x77ae28
0043e3d1  CALL dword ptr [0x006cc214]    ; LeaveCriticalSection
0043e3d7  TEST ESI,ESI
0043e3d9  JZ 0x0043e43f                  ; no node: the pops and the RET
0043e3db  CMP dword ptr [ESI + 0x8],0x0  ; the node's clear flag
0043e3df  JZ 0x0043e3ec
0043e3e1  MOV ECX,dword ptr [0x0077bd8c] ; ECX = the text box
0043e3e7  CALL 0x004fb6a0                ; textbox_line_list_clear (names.tsv): empties the box
0043e3ec  MOV EAX,dword ptr [ESI]        ; EAX = the node's text pointer
0043e3ee  TEST EAX,EAX
0043e3f0  JZ 0x0043e41a                  ; no text: skip the splitter and the text free
0043e3f2  MOV ECX,dword ptr [0x0077bd8c] ; ECX = the box (stack word one)
0043e3f8  MOV EBX,dword ptr [ESI + 0x4]  ; EBX = the node's colour
0043e3fb  PUSH 0x0                       ; stack word two: 0 here, 1 would append a blank line
0043e3fd  PUSH ECX
0043e3fe  CALL 0x0043e1a0                ; the line splitter: EAX the text, EBX the colour, RET 8
0043e403  MOV ECX,dword ptr [ESI]        ; the text pointer, re-read
0043e405  TEST ECX,ECX
0043e407  JZ 0x0043e41a
0043e409  PUSH 0x0                       ; flags
0043e40b  PUSH 0xc38                     ; line 0xc38
0043e410  MOV EDX,0x6d5460               ; .\Src\ChatDlg.cpp
0043e415  CALL 0x0040b3c0                ; SMemFree(text, tag, 0xc38, 0)
0043e41a  PUSH 0x0                       ; flags
0043e41c  PUSH 0xc39                     ; line 0xc39
0043e421  MOV EDX,0x6d5460
0043e426  MOV ECX,ESI                    ; ECX = the node
0043e428  CALL 0x0040b3c0                ; SMemFree(node, tag, 0xc39, 0)
0043e42d  MOV ECX,dword ptr [0x0077bd8c] ; ECX = the box
0043e433  XOR EDX,EDX                    ; EDX = 0
0043e435  CALL 0x004fba30                ; the scroll-to-top (chatdlg.md:308)
0043e43a  JMP 0x0043e3b0                 ; the next node gets its own lock cycle
0043e43f  POP EDI
0043e440  POP ESI
0043e441  POP EBX
0043e442  RET
```

The stack balances per cycle: each import takes its pushed word (stdcall,
the pefile names confirm), `FUN_0043e1a0` is a `RET 8` and `SMemFree` pops
both words, so ESP lands back on the entry value at the `RET`.

## Helpers

- `textbox_line_list_clear` (`FUN_004fb6a0`, names.tsv): kind 4 — frees the
  `+0x48` line chain, zeroes the selection words and returns 1; a null
  control returns 0. Here it runs on the box when the node's clear flag is
  set. textbox-line-list-clear.md reads this function as one of its callers.
- The line splitter (`FUN_0043e1a0`, no names.tsv row): `RET 8`, two stack
  words — the box at `[ebp+8]` and a flag at `[ebp+0xc]`. EAX is the text and
  EBX the colour, both carried in registers by the caller. It walks the text splitting at `'\n'`, NUL-terminates
  each line and sends it to `FUN_004fcff0` (ECX the box, EDX the line, the
  colour on the stack); with the second stack word set it sends one more
  line carrying the empty string at `0x6cc837` (pefile-era bytes: the word
  there is `00`). chatdlg.md:308 reads it as the line-by-line coloured
  insert.
- The scroll (`FUN_004fba30`, no names.tsv row): ECX the box, EDX the line
  index. A null box or a type word other than 4 raises the internal error
  (lines `0x271`/`0x272`); EDX clamps to the line count at `+0x54`, walks the
  `+0x48` chain through `+0x1c` links that many steps and stores the chosen
  line at `+0x50` with the index at `+0x58`, then invalidates through
  `+0x90` (`FUN_00507f60`) when set. EDX 0 picks the first line — the
  scroll-to-top of chatdlg.md:308.
- `SMemFree` (`FUN_0040b3c0`): the tagged free, mpq-archives.md:45 and
  gdi-driver.md:180 name it. Four inputs: ECX the pointer, EDX the file
  string, and two stack words, the line and the flags.
- `EnterCriticalSection` / `LeaveCriticalSection`: the IAT entries at
  `0x6cc218` / `0x6cc214`; the import names from pefile on
  `deps/bin/game.exe` (2026-12-17). The section word `0x77ae28` is the one
  chatdlg.md:42 and `chat_queue_node_new` (names.tsv) name for the queue.

## Globals

- `0x77ae28`: the queue's critical-section word, pushed to both imports.
- `0x77bdac`: the queue head; chatdlg.md:42 puts the tail at `0x77bdb0`.
  The drain unlinks under the lock and leaves the tail word as it is, which
  is why the head reaches 0 with the queue empty.
- `0x77bd8c`: the chat text box object, read per node and passed as ECX to
  the clear, the splitter and the scroll.
- The node (0x10 bytes, `chat_queue_node_new` `FUN_0043e250`, names.tsv,
  allocated at ChatDlg.cpp line `0xc1d`): `+0` the text copy (a len+1 buffer
  from line `0xc28`, or 0), `+4` the colour, `+8` the clear flag, `+0xc` the
  next link. The frees here run at lines `0xc38` (the text) and `0xc39` (the
  node), the tag `0x6d5460` resolving to `.\Src\ChatDlg.cpp` (image bytes,
  2026-12-17).

## Registers at the `RET`

EAX is the `LeaveCriticalSection` answer of the final, empty cycle. ECX is
the incoming ECX when the queue was empty and the box `DAT_0077bd8c` on the
run paths (the last write is `0x43e42d`, and the import stubs carry ECX
through). EDX is the incoming EDX on the empty queue and 0 on the run paths
(the `XOR` at `0x43e433`). EBX, ESI and EDI come back as they went in (the
pops), EBP is untouched, and ESP lands on the entry value. After the run the
queue head is 0 and the box word is untouched — the callees that would edit
the box are the ones the oracle hooks.

## The caller

`XrefsTo 0x43e3a0` on 2026-12-17 lists one site, `004418e8 -> 0043e3a0` in
`bnet_poll` (`FUN_00441500`, names.tsv): the tail runs the three timers
(`DAT_0077bdc0` and `DAT_0077bdb8` at `0x3a98`, `DAT_0077bdb8` at `0x3e8`)
and then this drain, which bn-poll.md:98 calls the closing of the poll.
chatdlg.md:45 records the same call as the empty of the queue into the text
box the Battle.net callbacks fill.

## Reproducing

```
cd tools/emu && .venv/bin/python chat_queue_drain.py --exe /path/to/game.exe --mutation-check
```

40 cases and 36 planted defects, 9 of the cases fixed: the empty queue, one
node without text or clear flag, one with text, one with the clear flag
only, one with both, the three-node mixed chain (the re-entry per node), a
two-node chain whose second has text, the empty queue with the incoming
registers set apart, and one node with the box clear. The oracle hooks the
clear, the splitter, the scroll and `SMemFree` as recorders — each logs its
address, the ECX/EDX/EAX/EBX at the call and the stack words — replaces the
two import slots with recorders that take the section word, and runs
game.exe's own code for the body, with the nodes and the text in scratch
heap. Runs on 2026-12-17: the default count answers `ok: 40 cases` with 36
mutants caught, and `--count 1` answers `ok: 9 cases` with the 36 mutants
caught.