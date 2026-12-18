# SOURCE: message box three text — game.exe 1.14d

Row `004332b0` (205 bytes) of `build/gaps/functions.tsv` carried status
`cited` on 2026-12-18 (`python3 tools/gaps.py`): module SRC, file
`Src/MainMenus.cpp`, one caller, five callees. The cites are the message
box table row at frontend-mainmenus.md:505 ("ECX, EDX, stack two more
texts, callback (`ret 0xc`) | 0xf1 485x290, OK 0xf2, 0xf3 title (Font30),
0xf4, 0xf5 (Font24), 0xf6 in colour 4 (Font16)"), the raise table at
frontend-mainmenus.md:630 ("Message box: title and three texts |
`FUN_0043b9f0`"), the code 6 / twin 10 internal-error path at
frontend-mainmenus.md:578 ("`FUN_004332b0` raises the box with the wide
text as its second line") and the `FUN_004330a0` call-site list at
frontend-mainmenus.md:497. The oracle is
`tools/emu/message_box_three_text.py`; the queue item that brought it here
is BK743. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x4332b0 0x43337b /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004332b0` | `message_box_three_text` | 205 bytes, `RET 0xc`, ECX the title, EDX the text, stack the second text, the third text and the callback (its one caller `FUN_0043b9f0` at 0x43bbb2): frees the popup controls (`FUN_0042f3f0`), then builds the 0xf1 485x290 box record (`FUN_0042f3a0`), makes it modal (`FUN_004fa470`) and sets its +8 bit 3 (`FUN_004fa420`); the OK button 0xf2, the title 0xf3, the texts 0xf4 / 0xf5 (colour 0) and 0xf6 (colour 4) follow, each record enabled and its text written by `FUN_004330a0` (title and second text via the frame and EDX, the third through `[EBP+0xc]`); the callback from `[EBP+0x10]` lands in `DAT_007795bc` and comes back in EAX. `XrefsTo 0x4332b0` on 2026-12-18 lists one caller, `FUN_0043b9f0` at 0x43bbb2. `tools/emu/message_box_three_text.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md). `d2d`
has its own message boxes (not compared). The name follows the sibling
`message_box_two_text` (`FUN_004331c0`, names.tsv).

## `FUN_004332b0` (`message_box_three_text`)

205 bytes, `0x4332b0..0x43337a`, `55 8b ec 51 53 56 57 8b fa 89 4d fc …`
(read from the PE image at the file offset of `0x4332b0`, 2026-12-18):

```
004332b0  PUSH EBP
004332b1  MOV EBP,ESP
004332b3  PUSH ECX                        ; the title, [EBP-4]
004332b4  PUSH EBX
004332b5  PUSH ESI
004332b6  PUSH EDI
004332b7  MOV EDI,EDX                     ; the text
004332b9  MOV [EBP - 0x4],ECX
004332bc  CALL 0x0042f3f0                 ; frees the popup controls, empties the list
004332c1  MOV ECX,0xf1
004332c6  CALL 0x0042f3a0                 ; the box record (485x290)
004332cb  MOV ESI,EAX
004332cd  PUSH 0x1
004332cf  PUSH ESI
004332d0  CALL 0x004fa470                 ; the modal setter
004332d5  PUSH 0x1
004332d7  PUSH ESI
004332d8  CALL 0x004fa420                 ; the +8 bit 3 setter
004332dd  MOV ECX,0xf2
004332e2  CALL 0x0042f3a0                 ; the OK button record
004332e7  PUSH 0x1
004332e9  PUSH EAX
004332ea  CALL 0x004fa420
004332ef  MOV ECX,0xf3
004332f4  CALL 0x0042f3a0                 ; the title record
004332f9  MOV ESI,EAX
004332fb  PUSH 0x1
004332fd  PUSH ESI
004332fe  CALL 0x004fa420
00433303  MOV EDX,[EBP - 0x4]             ; the title
00433306  PUSH 0x0
00433308  PUSH ESI
00433309  XOR BL,BL                       ; colour 0, low byte only
0043330b  CALL 0x004330a0                 ; menu_message_lines(title, 0)
00433310  MOV ECX,0xf4
00433315  CALL 0x0042f3a0                 ; the first text record
0043331a  MOV ESI,EAX
0043331c  PUSH 0x1
0043331e  PUSH ESI
0043331f  CALL 0x004fa420
00433324  PUSH 0x0
00433326  PUSH ESI
00433327  MOV EDX,EDI                     ; the text
00433329  CALL 0x004330a0
0043332e  MOV ECX,0xf5
00433333  CALL 0x0042f3a0                 ; the second text record
00433338  MOV ESI,EAX
0043333a  PUSH 0x1
0043333c  PUSH ESI
0043333d  CALL 0x004fa420
00433342  MOV EDX,[EBP + 0x8]             ; the second text
00433345  PUSH 0x0
00433347  PUSH ESI
00433348  CALL 0x004330a0
0043334d  MOV ECX,0xf6
00433352  CALL 0x0042f3a0                 ; the third text record
00433357  MOV ESI,EAX
00433359  PUSH 0x1
0043335b  PUSH ESI
0043335c  CALL 0x004fa420
00433361  MOV EDX,[EBP + 0xc]             ; the third text
00433364  PUSH 0x4                        ; colour 4
00433366  PUSH ESI
00433367  CALL 0x004330a0
0043336c  MOV EAX,[EBP + 0x10]            ; the callback
0043336f  POP EDI
00433370  POP ESI
00433371  MOV [0x007795bc],EAX            ; DAT_007795bc
00433376  POP EBX
00433377  MOV ESP,EBP
00433379  POP EBP
0043337a  RET 0xc
```

The function reads none of the four text pointers and the callback: it
hands them on. `XOR BL,BL` at `0x433309` clears the low byte of EBX only,
so the four text writes carry the incoming EBX with its low byte cleared.
The callback store sits between `POP ESI` and `POP EBX`, and EAX keeps the
callback through the rest of the epilogue.

## Helpers

- `FUN_0042f3f0` (frontend-mainmenus.md:29 — it frees the popup controls
  and empties the popup list `DAT_00779450`): called with no stack
  words; the oracle hooks it as a recorder.
- `FUN_0042f3a0` (frontend-mainmenus.md:29 "the same for a second, popup
  list (`DAT_00779450`, count `DAT_00779948`, at most 64)"): ECX a record
  index, the answer the record pointer; the oracle hooks it and answers a
  fresh record per call (0x510000 + 4 × the call number).
- `FUN_004fa470` (frontend-mainmenus.md:32 "sets the modal control
  `DAT_007d55d4` and `DAT_007d55e8"`): the box record and the flag 1; two
  stack words, the oracle hooks it as a recorder.
- `FUN_004fa420` (frontend-mainmenus.md:33 "sets or clears its +8 bit 3",
  its own row in popup_record_mask.md): the control and the on flag; two
  stack words, the oracle hooks it as a recorder.
- `FUN_004330a0` (`menu_message_lines`, names.tsv: "Writes message-box
  text: copies the string into a zeroed stack buffer …"; frontend-
  mainmenus.md:490 "`FUN_004330a0` writes each text, a line per `\n`, in
  colour 0 or 4"): the record and the colour word on the stack, the text
  in EDX, EBX the pass-through; two stack words, the oracle hooks it as a
  recorder.

## Registers at the `RET`

EAX: the callback from `[EBP + 0x10]` (the `MOV` of `0x43336c` is the last
write; the pops keep it). EBX: the incoming value restored by `POP EBX` at
`0x433376` — the `XOR BL,BL` of `0x433309` touched the live EBX only. ESI,
EDI and EBP come back as they went in. `DAT_007795bc` holds the callback.
ESP lands on the entry value plus 0x10; the `RET 0xc` pops the return word
and the three stack words.

## The caller

`XrefsTo 0x4332b0` on 2026-12-18 lists one site: `0043bbb2 -> 004332b0
[UNCONDITIONAL_CALL]` in `FUN_0043b9f0` (the message dispatcher; the gaps
row marks the file Src/MainMenus.cpp). The code 6 / twin 10 window
`0x43bb81..0x43bbbf`:

```
0043bb81  CALL 0x00524a30                 ; the TBL string
0043bb86  MOV EDX,EAX
0043bb88  LEA ECX,[EBP - 0xc0c]
0043bb8e  CALL 0x00526790                 ; narrow_to_wide
0043bb93  PUSH 0x4336c0                   ; the callback
0043bb98  LEA ECX,[EBP - 0xc0c]
0043bb9e  PUSH ECX                        ; the third text
0043bb9f  LEA EDX,[EBP - 0x100c]
0043bba5  PUSH EDX                        ; the second text
0043bba6  LEA EDX,[EBP - 0x40c]
0043bbac  LEA ECX,[EBP - 0x80c]
0043bbb2  CALL 0x004332b0
0043bbb7  POP EDI
...
0043bbbf  RET
```

Four frame buffers go in as the title (`[EBP-0x80c]`), the text
(`[EBP-0x40c]`), the second (`[EBP-0x100c]`) and the third text
(`[EBP-0xc0c]`), with the handler `0x4336c0` as the callback — the
internal-error path frontend-mainmenus.md:572..578 describes ("a null
`text` is the internal-error path at line 0x2ad followed by `exit(-1)`.
Otherwise `narrow_to_wide` converts `text` into that buffer … and
`FUN_004332b0` raises the box with the wide text as its second line").

## Reproducing

```
cd tools/emu && .venv/bin/python message_box_three_text.py --exe /path/to/game.exe --mutation-check
```

40 cases and 29 planted defects, 12 of the cases fixed: the default set of
distinct pointers, a null second text, a null third text, a null callback
with a null seeded global, a wild callback over `0x7795bc00`, null title
and text, small callback and seed words, wild text pointers, an incoming
EBX with its low byte clear, a `0xffffffff` seeded global, low pointers
including the callback at the record base, and sign words with an EBX of
`0xffffff80`. The oracle runs game.exe's own code for the body with the
five callees hooked as recorders; it claims the call order, the six record
indices, the modal and enable flags, the four text writes with their
colour words, texts and the EBX the `XOR BL,BL` leaves, the callback store
into `DAT_007795bc` and the EAX the `RET` keeps.