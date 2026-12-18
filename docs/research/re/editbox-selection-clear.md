# FUN_004fdcc0 — `editbox_selection_clear`

The kind-1 edit box loses its selection pair. `focus_control_set`
(`FUN_004f91c0`, unnamed-frontier.md) reads the focused control from
`DAT_0x7d55c8`; when a new control takes the focus the old one first arrives here,
in ECX, through the call at 0x4f91d5. Five other callers reach it the same way
(`FUN_004fe9f0`, `FUN_004feae0`, `FUN_004fe3b0`, `d2d_editbox_mouse`,
`FUN_004ff050`; XrefsTo 2026-12-17).

## The disassembly (0x4fdcc0..0x4fdd00, RET with no stack words)

| Address   | Instruction                       | Reading                                    |
|-----------|-----------------------------------|--------------------------------------------|
| 0x4fdcc0  | `TEST ECX,ECX` / `JNZ 0x4fdce3`   | a null control falls into the error path; non-null jumps to the kind check |
| 0x4fdcc4  | `PUSH 0x1a4`                      | the null line                              |
| 0x4fdcc9  | `CALL FUN_00408090`               | assert helper: returns its site in EAX     |
| 0x4fdcce  | `PUSH EAX` / `PUSH 0x6cc837`      | the report's two words                     |
| 0x4fdcd4  | `CALL FUN_00408a60`               | the internal-error report                  |
| 0x4fdcd9  | `ADD ESP,0xc` / `PUSH -1`         |                                             |
| 0x4fdcde  | `CALL FUN_00681e09`               | exit(-1), does not return                    |
| 0x4fdce3  | `CMP dword ptr [ECX],1` / `JZ`    | the kind must read 1, the edit box         |
| 0x4fdce8  | `PUSH 0x1a6` / `JMP 0x4fdcc9`     | the wrong-kind line joins the same tail    |
| 0x4fdcef  | `MOV dword ptr [ECX+0x54],-1`     | the anchor goes to -1, "no anchor"         |
| 0x4fdcf6  | `MOV dword ptr [ECX+0x58],0`      | its partner goes to 0                      |
| 0x4fdcff  | `RET`                             |                                            |

## What the two words mean

`editbox_has_selection` (004fdc70, src-frontier.md) answers 0 when +0x54 is -1 or
equals +0x58 and 1 otherwise, and `editbox_key`'s arrow handlers copy the caret
index (+0x25c) into both to start a selection (src-editbox-caret.md). So (-1, 0)
is the "no selection" pair this function restores when an edit box loses the
focus. The internal-error path is runtime-support.md's trio: line constant,
`FUN_00408a60` against the empty file string at 0x6cc837, `FUN_00681e09(-1)`.

## The oracle

`tools/emu/editbox_selection_clear.py` hooks the assert helper (the line constant
comes back as a fixed site), the report and exit(-1), then runs the real code:
fixed cases cover a dirty pair, an already-clear pair, the null control and two
wrong kinds; random cases bend kind, nullness and both words. Planted defects —
the null path reporting the kind line, the kind test inverted, any kind
accepted, the anchor zeroed instead of -1, the two words swapped, the partner
word left alone and a zero exit code on the assert paths — each diverge on a
fixed case at both `--count 60` and `--count 1`. d2d has no D2Win counterpart yet (no porting claim).