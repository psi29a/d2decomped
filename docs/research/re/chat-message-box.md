# The chat message box `FUN_00440140`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly of `0x440140..0x4401b4` (117 bytes) with the Ghidra `Disasm`
script, 2026-12-22.  The persistent oracle is
`tools/emu/chat_message_box.py`:

```sh
cd tools/emu && .venv/bin/python chat_message_box.py --exe /path/to/game.exe --mutation-check
```

`FUN_00440140` opens the chat screen's one-line message box.  ECX carries the
text and EDX the callback; the function takes no stack word and ends in a plain
`RET`.  It frees the stacked controls, takes the three entries of that box, puts
the text in the text entry and stores the callback, with `0x43eb00` standing in
when none is given.  chatdlg.md:337 records the same reading and :39 records the
callback that `FUN_0043eb10` reads.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00440140` | `chat_message_box` | ECX the text, EDX the callback, no stack word, plain `RET`.  `chatdlg_stack_free` (`FUN_0043EA20`) runs first, then the entry lookup `FUN_0043E9D0` for 0x21, 0x22 and 0x24 in that order.  The 0x21 control goes to `FUN_004FA470` with the flag 0 and to `FUN_004FA420` with 1, the 0x22 control to `FUN_004FA420` with 1, the 0x24 control to `FUN_004FA420` with 1, and then `FUN_004FC9B0` takes the three zero stack words with EDX the text and ECX the 0x24 control.  `DAT_0077BDA4` gets the callback, or `0x43EB00` when it is null.  XrefsTo: 10 (2026-12-22) | no counterpart: d2d has no Battle.net chat screen to open a message box on |

## The disassembly

```text
00440140  PUSH EBX
00440141  PUSH ESI
00440142  PUSH EDI
00440143  MOV EDI,EDX                      ; the callback
00440145  MOV EBX,ECX                      ; the text
00440147  CALL 0x0043ea20                  ; chatdlg_stack_free
0044014c  MOV EAX,0x21
00440151  CALL 0x0043e9d0                  ; the box of the message
00440156  MOV ESI,EAX
00440158  PUSH 0x0
0044015a  PUSH ESI
0044015b  CALL 0x004fa470                  ; (box, 0)
00440160  PUSH 0x1
00440162  PUSH ESI
00440163  CALL 0x004fa420                  ; (box, 1)
00440168  MOV EAX,0x22
0044016d  CALL 0x0043e9d0                  ; its button
00440172  PUSH 0x1
00440174  PUSH EAX
00440175  CALL 0x004fa420
0044017a  MOV EAX,0x24
0044017f  CALL 0x0043e9d0                  ; its text
00440184  MOV ESI,EAX
00440186  PUSH 0x1
00440188  PUSH ESI
00440189  CALL 0x004fa420
0044018e  PUSH 0x0
00440190  PUSH 0x0
00440192  PUSH 0x0
00440194  MOV EDX,EBX                      ; the text
00440196  MOV ECX,ESI                      ; the text control
00440198  CALL 0x004fc9b0
0044019d  TEST EDI,EDI
0044019f  MOV dword ptr [0x0077bda4],EDI   ; the callback
004401a5  JNZ 0x004401b1
004401a7  MOV dword ptr [0x0077bda4],0x43eb00
004401b1  POP EDI
004401b2  POP ESI
004401b3  POP EBX
004401b4  RET
```

`FUN_0043E9D0` pushes the control of an entry on the stack at `DAT_0077ADA8` and
answers it, so the three entries are stacked as they are taken;
`chatdlg_stack_free` walks that array and frees what it holds.  `FUN_004FA470`
and `FUN_004FA420` are the two `+8` bit setters chatdlg.md documents: the first
stores a record word, the second ORs `DAT_006CE274` in on a nonzero flag and ANDs
`DAT_006CE2F4` in on a zero one.  `FUN_004FC9B0` puts a string in a control.

## The callers

`XrefsTo 0x440140` on 2026-12-22 lists ten call sites: `FUN_00440DE0` at
`0x440f8b`, `FUN_004412A0` at `0x4412c5`, `FUN_004413E0` at `0x441403`,
`FUN_00442180` at `0x4422f8`, `FUN_004423B0` at `0x442644`, `FUN_004428D0` at
`0x442844`, `FUN_004439F0` at `0x443bf9`, `FUN_00446A00` at `0x446a57`,
`FUN_00448E30` at `0x448ed6` and `FUN_00448F60` at `0x449006`.  chatdlg.md:337
names the same ten functions.

## The oracle

The five callees are hooked and each records what it was handed.  A case sets the
control-stack count and its slots, the text and the callback, and the observables
are the ordered call log, the control-stack array, `DAT_0077BDA4`,
`DAT_006CE274`, `DAT_0077BBF0`, seven registers, ESP and `EIP == emu.RET_MAGIC`.
Fixed cases cover an empty stack, a partly filled one, holes in the slots, slots
of ones and mixed slot values; random cases re-roll the slots and the count.
Sixteen planted defects — the button entry taken as its sibling 0x23, the text
entry dropped, the modal flag taken as 1, the modal call dropped, the button and
text enable flags taken as 0, the button enable dropped, the text going to the
button control, the text setter's words taken as 1, the slots cleared by the
caller, one slot left stacked, the flag word undone, the callback stored as given
and the close callback used for a callback that is given — are each caught by a fixed case, which is
what lets `--count 1` pass the mutation check.  300 cases pass with the mutants
caught at the default count and at `--count 1`.