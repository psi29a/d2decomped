# FUN_005009d0 — `button_font_label_set`

A setter for the label pair a kind-6 record carries (frontend-menu-table.md: "the
label at `+0x64`", the font word at `+0x60`). bnet-gateway-label.md documents one
hand-off into it ("the unlabeled text setter"): the gateway entry kept at
`DAT_007795ac`, EDX = 0xa, the mapped wide buffer and a zero stack word.

## The disassembly (0x5009d0..0x500a11, fastcall + two stack words, RET 8)

| Address   | Instruction                            | Reading                                         |
|-----------|----------------------------------------|-------------------------------------------------|
| 0x5009d3  | `CMP dword ptr [ECX],6` / `JZ`         | the record's kind must read 6                    |
| 0x5009d8  | `PUSH 0x84`                            | the kind line                                    |
| 0x5009dd  | `CALL FUN_00408090`                    | assert helper: returns its site in EAX           |
| 0x5009e3  | `PUSH 0x6cc837` / `CALL FUN_00408a60`  | the internal-error report                        |
| 0x5009f2  | `CALL FUN_00681e09`                    | exit(-1), does not return                        |
| 0x5009f7  | `MOV EAX,[EBP+0xc]`                    | stack word one                                   |
| 0x5009fa  | `MOV [ECX+0x60],EDX`                   | the font id in EDX lands at +0x60                |
| 0x5009fd  | `MOV EDX,[EBP+8]`                      | stack word zero, a u16-unit string               |
| 0x500a00  | `MOV [ECX+0x264],EAX`                  | word one lands at +0x264                         |
| 0x500a06  | `ADD ECX,0x64` / `CALL FUN_005267e0`   | wide_copy: dst = +0x64, src = the string         |
| 0x500a0f  | `RET 8`                                |                                                 |

`wide_copy` copies u16 units up to and including its NUL and hands its destination
back in EAX (`MOV EAX,ECX` at 0x5267e0), so a success answers `ctrl+0x64`; both
callers ignore the answer. The internal-error path is runtime-support.md's trio:
line 0x84, `FUN_00408a60` against the empty file string at 0x6cc837,
`FUN_00681e09(-1)`.

## The callers

XrefsTo on 2026-12-17 lists seven call sites: six in `FUN_004313d0` (0x4314b2
through 0x431542, each with ECX a control and EDX = 0xa, one stack word the loop's
buffer and 0) and one in `FUN_00431af0` at 0x431c1c (the gateway hand-off above,
`MOV ECX,[DAT_007795ac]`).

## The oracle

`tools/emu/button_font_label_set.py` leaves wide_copy running for real and reads
its result back: fixed cases cover a label hand-off with a nonzero callback word,
an empty string and two wrong kinds; random cases bend kind, font id, callback
word and string length. Six planted defects — any kind accepted, the label copied
4 bytes up, the callback word taking the text pointer, the terminator left out,
the answer zeroed and the font slot left untouched — each diverge on a fixed case
at both `--count 60` and `--count 1`. The argument order matters: the gateway caller pushes the literal zero first
and the string pointer last, so the string pointer itself arrives at `[EBP+8]`.