# The d2notify command `FUN_0043e780`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly of `0x43e780..0x43e858` with Ghidra headless (Disasm, measured
2026-12-19). chatdlg.md documents it as the `/d2notify` command of the typed
line; `XrefsTo 0x43e780` measured on the same date lists its one call site,
chatdlg_typed_line (`FUN_004423b0`) at `0x4423f4`, which loads a command word
from the image into EBX and the typed line (EDI) into EAX first. The image holds
`/d2notify` at `0x6d56c0`; the two message texts were read from the image the
same day: `0x6d54a8` "Player entering/leaving notifications are enabled." (50
characters) and `0x6d5474` "Player entering/leaving notifications are
disabled." (51 characters), matching the two copy sizes in the code. The name
below is the one the tracing agent chose.

```sh
cd tools/emu
.venv/bin/python d2notify_toggle.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043e780` | `chatdlg_d2notify_toggle` | EAX the line, EBX the command word. A strlen walk measures the command into ESI; `chatdlg_prefix_compare` (`FUN_0043e6e0`, EAX prefix = EBX, stack word the original EAX) answers and non-zero returns 0; the byte at `line[command length]` must be a space or the string end NUL, else 0. The identical prefix compare runs a second time, and only now a non-zero answer skips the toggle while still returning 1. Otherwise `DAT_0077bd54` := (its old value == 0); a 0x200-byte frame buffer at EBP-0x300 is zero-filled, the disabled or enabled image text is copied to EBP-0x100, `FUN_00526320` (`utf8_to_units`: ECX dst, EDX src, one stack size 0x200) converts it into the buffer, and when `DAT_0077bd8c` (the chat box pointer global) is non-null `FUN_004fc9b0` receives that pointer in ECX, the converted buffer in EDX and three pushed words read back as (3, 0, 1). Returns 1; else 0. Caller above | not compared: d2d has no chat screen command ladder yet |

## The disassembly

```text
0043e780 PUSH EBP frame; SUB 0x300; PUSH ESI/EDI; EDI = the original EAX (line)
0043e78d EAX = EBX (command); a strlen walk ends with ESI = the command length
0043e79f PUSH EDI (the line) / EAX = EBX / CALL 0x43e6e0   ; prefix compare #1
0043e7a9 JNZ done0                                        ; non-zero: return 0
0043e7af AL = [line + ESI]                                ; the byte after the command
0043e7b2 CMP 0x20 / JZ gated; TEST/JNZ done0              ; must be space or NUL
0043e7be PUSH EDI / EAX = EBX / CALL 0x43e6e0             ; the same compare again
0043e7c8 JNZ done1                                        ; non-zero: return 1, no toggle
0043e7cc CMP [0x77bd54],0; SETZ DL; STOSD x0x80 of zeros at EBP-0x300
0043e7ea JZ off_branch                                    ; DL = (old value == 0), stored back
0043e7ec copy 0xc dwords + word + byte from 0x6d54a8 to EBP-0x100   (enabled)
0043e803 copy 0xd dwords from 0x6d5474                    (disabled branch)
0043e815 PUSH 0x200; EDX = EBP-0x100; ECX = EBP-0x300; CALL 0x526320
0043e82b ECX = [0x77bd8c]; null skips the add
0043e835 PUSH 1 / PUSH 0 / PUSH 3 / EDX buffer / CALL 0x4fc9b0      (ret 0xc)
0043e846 done1: EAX = 1; 0043e851 done0: EAX = 0; RET
```

## The oracle

tools/emu/d2notify_toggle.py hooks the prefix compare with per-case scripted
answers (the two recorded calls carry the same arguments, which checks that the
second call really is the same test), requires the zero-fill window to read as
zeros when `utf8_to_units` is called, captures the converted text and writes a
pre-drawn payload there that the text-list add must then receive, toggles the
flag case by case and compares the returned value, `DAT_0077bd54`, the ESP and
the event list against a model computed from the inputs. Seven fixed cases plus
random ones; nine planted defects are caught at the default count and at
`--count 1` (the run above prints them).