# SOURCE: the text-box line-list clear — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `004fb6a0`, cited in
chatdlg.md as the empty a chat box takes and in frontier-ring.md inside
`textbox_destroy`. Read from the disassembly of the function and of its free
helper; run by `tools/emu/textbox_line_list_clear.py` (`--mutation-check`) with a
seeded control, a chain of line nodes and the debug free hooked. Re-check with
`python3 tools/ghidra/fn.py 004fb6a0`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fb6a0` | `textbox_line_list_clear` | fastcall ECX the control, a plain `RET` and no stack words. A null control answers 0. The control's first dword has to read 4 or the internal error raises (line 0xde). `[ecx+0x48]` heads a chain of line nodes; per node the body frees five member pointers at `+0`..`+0x10` that are set, with `FUN_0040b3c0(member, ".\\Src\\D2WinTextBox.cpp", 0xe7, 0)`, then the node itself with line 0xe9, and steps to the next node at `+0x1c` until a null next. The body then zeroes the control's `+0x50`, `+0x48`, `+0x4c`, `+0x54` and `+0x58` and answers 1. An empty list skips the frees and still zeroes those five words and answers 1. 34 xref sites in 19 callers (XrefsTo 2026-12-15) | not compared with d2d yet |

## The free

`FUN_0040b3c0` is the debug free of src-frontier.md:17 — `FUN_0040b3c0(block=ECX,
file=EDX, line=[EBP+8], 0)`, `RET 8`, which releases the block through
`FUN_00409ab0` (`pool_free_block`). The string the body loads into EDX at
0x6dc840 reads `.\Src\D2WinTextBox.cpp`, which is the file the two lines 0xe7 and
0xe9 point into.

## The control

| Offset | Field | Role |
|---|---|---|
| +0x0 | kind | must read 4 |
| +0x48 | lines | the head of the line-node chain |
| +0x4c | — | zeroed at the end |
| +0x50 | count | what `textlist_count` (004fbe90) takes as the head of the chain it counts: a step per `+0x1c` load, the null one that ends the walk counted with them (`tools/emu/textlist_count.py`) |
| +0x54 | — | zeroed at the end |
| +0x58 | — | zeroed at the end |

A line node carries its five member pointers at `+0`..`+0x10` and its next link at
`+0x1c`; the inner loop compares ESI against 5, so a sixth member word is left
alone. `textlist_set_extra` (004fb740) writes +0xa0 and +0xa4 of the same control
kind, which is past the six words the clear touches.

## The callers

XrefsTo on 2026-12-15 lists 34 call sites in 19 functions. Three carry a name in
names.tsv: `textbox_destroy` (004fc960), `screen_state_teardown` (0043a650) and
`bnet_progress_display_set` (0042f990). The sixteen left unnamed are
`FUN_0042ff20`, `FUN_004307a0`, `FUN_00436ad0`, `FUN_004380f0`, `FUN_00438560`,
`FUN_004390a0`, `FUN_00439210`, `FUN_00439840`, `FUN_0043adb0`, `FUN_0043e3a0`,
`FUN_0043e630`, `FUN_0043f0e0`, `FUN_00442c20`, `FUN_00442e30`, `FUN_00442eb0`
and `FUN_004450d0`. chatdlg.md:308, :313 and :324 read three of them
(`FUN_0043e3a0`, `FUN_0043e630` and `FUN_0043f0e0`) as the empty of a chat box
before new text or a refilled list.

## The frame

`PUSH EBP; MOV EBP,ESP; PUSH ECX` and a plain `RET`. The control is saved at
`EBP-4`, EDI walks the chain and ESI the member index. EBX and ESI are pushed on
the path that has a list and popped there, so the empty-list path leaves them at
whatever the caller put in. EDX ends at 0x6dc840 when the body freed anything and
at 0 when it freed nothing.
