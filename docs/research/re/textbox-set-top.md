# FUN_004fba30 — `textbox_set_top`

Sets the top visible row of a kind-4 text box (frontend-text-box.md). ECX is
the control, EDX the wanted top; the function answers 1 with a plain RET. Its
callers span the UI: chatdlg scrolls its boxes with it (`FUN_004fba30`, 0 at
chatdlg.md:308), the realm list restores a kept top through it (chatdlg.md:351),
and textbox_list_key FUN_004fc3f0 plus d2d_scrollbar_mouse call it when a top
change scrolls (frontier-ring.md). XrefsTo on 2026-12-17 lists fourteen call
sites in twelve functions and no data references (/tmp/t530_xref.txt), matching
the TODO row's count of appelants. The control fields follow
frontend-text-box.md: `+0x48` the first row (a line holds five cell pointers, a
colour at `+0x14` and the next line at `+0x1c`), `+0x54` the line count, `+0x90`
the scrollbar; `+0x50`/`+0x58` are the cached top row's node and its index.

## The disassembly (0x4fba30..0x4fbaa3)

| Address   | Instruction                          | Reading                                                |
|-----------|--------------------------------------|--------------------------------------------------------|
| 0x4fba32  | `JNZ` past a raise                   | a null control pushes line 625 into the assert trio     |
| 0x4fba56  | `JZ`                                 | a first dword other than 4 pushes line 626 and re-joins the trio; both raises run FUN_00408090 (line -> message), FUN_00408a60 with the empty-string word, `ADD ESP,0xc`, then -1 to FUN_00681e09 — they do not return |
| 0x4fba5f  | `MOV EAX,[ECX+0x54]; JL; MOV EDX,EAX` | the top clamps: EDX = min(top, count), signed          |
| 0x4fba68  | walk                                 | from `[ECX+0x48]`, at most EDX steps through `+0x1c`; a null next leaves EAX on the last row reached, the step limit leaves it on row index min(top, count) |
| 0x4fba87  | `JZ`                                 | an empty list stores nothing and keeps the old words    |
| 0x4fba89  | store                                | `[ECX+0x50] = EAX`, `[ECX+0x58] = EDX` — the cached top row |
| 0x4fba99  | `CALL 0x507f60`                      | when `+0x90` is set, scrollbar_set_pos runs for real with the clamped top; it kind-checks 5, clamps to its `+0x48` range and stores `+0x4c`. The sync happens even when nothing was stored |
| 0x4fbaa3  | `RET`                                | EAX = 1; ESI/EDI are pushed and popped around the walk, so they come back as sent |

So a top at or above the count walks until a null next stops it on the last row
and the index still stores the clamped count, a negative top is stored as it is
(the bar's setter keeps it too), and the sync runs on each path that passes the
two raises.

## The oracle

`tools/emu/textbox_set_top.py` plants the control (its type word, the `+0x54`
count matching the `+0x48` chain of row nodes linked through `+0x1c`), two stale
words behind `+0x50`/`+0x58` that must survive a no-store run and the bar with
its kind 5 and range when linked. The assert trio and the error exit are hooked —
the getter logs its line, AppError logs the empty-string word it was handed, the
exit stops the machine; set_pos runs for real and its stored `+0x4c` is checked.
Six fixed cases cover the null control, a type 7 control, a top inside a six-row
chain, a top above a two-row count (the clamp and the short-chain stop together),
a negative top with the bar linked and an empty list whose stale words must stay;
random padding brings the total to 60. The comparison is the ordered trio log,
EAX = 1, ESP after the plain RET, ESI/EDI as sent, the two cached words or their
survival and the bar's position word. Run `cd tools/emu && .venv/bin/python textbox_set_top.py --exe /path/to/game.exe --mutation-check` (2026-12-17): six planted defects — the top not clamped
to the count, a null-ended walk predicted to store nothing, the cache one row
ahead of the real walk, the bar synced with the unclamped top, a negative top
stored as 0 and EAX answering 0 instead of 1 — each diverges on a fixed case at the default count and at `--count 1`. No counterpart in d2d: the text
box is not ported.