# FUN_004fc5e0 — `textlist_set_scroll_range`

Traced 2026-12-17 with tools/emu/textlist_set_scroll_range.py. 58 bytes, one direct
caller plus a carried reference.

## Disassembly (0x4fc5e0..0x4fc615)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 004fc5e0 | `TEST ECX,ECX` / `JNZ 0x4fc603` | a null control falls into the error path; non-null jumps to the kind check |
| 004fc5e4 | `PUSH 0x582` / `CALL 0x408090` | d2d_assert_caller_address with this entry's line, hands the call site back in EAX |
| 004fc5ee..f4 | `PUSH EAX` / `PUSH 0x6cc837` / `CALL 0x408a60` | the internal-error report with the empty string |
| 004fc5fc | `PUSH -1` / `CALL 0x681e09` | exit(-1) |
| 004fc603 | `CMP dword ptr [ECX],0x4` / `JZ` | the control's kind must be 4, the text list |
| 004fc608 | `PUSH 0x583` / `JMP 0x4fc5e9` | the wrong-kind line joins the same error path below the CALL |
| 004fc60f | `MOV ECX,[ECX+0x90]` / `JMP 0x507f20` | the scrollbar child at +0x90 becomes ECX and the tail sets its range |

## Reading

Fastcall with no stack words: ECX = a kind-4 control, EDX = the range value. The
character-select scrolling path calls it only when `total - visible > 0`
(char-select.md): record `0x779c84`'s list gets its scrollbar's range from that
computation (`FUN_0043ae30` at 0x43b045..4d, which then continues with
`FUN_00514d80`). A null control or a kind other than 4 runs the line-0x582/0x583
internal error and exit(-1); both paths share the code below the assert CALL, so
the report sees the same site from either. A valid control tail-jumps to
`scrollbar_set_range` (`FUN_00507f20`, src-frontier.md) with its scrollbar child —
the pointer at +0x90, which that target asserts is kind 5 — and EDX passes through
untouched; the range lands in the child's +0x48 under the child's own rules. The
sibling `textlist_clear` (`FUN_004fc6a0`) forwards the same way to a different
scrollbar setter, also called only from `FUN_0043ae30`.

## Oracle

    cd tools/emu && .venv/bin/python textlist_set_scroll_range.py --exe /path/to/game.exe --mutation-check

The oracle hooks the assert helper (the line constant in, a fixed site out), the
error report, exit(-1) and the tail target; its event log must read
assert→report→exit on the failure paths and set_range(child, value) on the valid
one, with the child taken from +0x90 rather than the decoy word at +0x8c. Fixed
cases cover a plain forward with a nonzero range, the null control, kind 5 and a
large wrong kind; six planted defects — the null path reporting the kind line, the
kind test inverted or dropped, the child read from +0x8c, the value not forwarded
and a zero exit code — diverge on them. The scrollbar hook also checks that the
return word at ESP is `emu.RET_MAGIC`, so a CALL/RET shape cannot stand in for
the tail jump. ESP returns to where the call began and EBX, ESI and EDI are left
as they were. At the default count 60 cases pass; `--count 1` runs the four fixed
cases; the mutants are caught in both modes.