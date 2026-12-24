# FUN_00410740 — `log_vprintf_to`

The variadic log writer runtime-support.md names as `FUN_00410740(log, "%s", ...)`
(line 287; line 131 logs into the `LOG` log through it, and exceptions.md groups
it with `FUN_004106b0` as writing "without a line end"). It is the sibling of
`log_record_value` (00410700, log-record.md): same queue callee, different slots.

## The disassembly (0x410740..0x410786, three stack words, plain RET)

| Address   | Instruction                            | Reading                                          |
|-----------|----------------------------------------|--------------------------------------------------|
| 0x410743  | `MOV EAX,[EBP+0xc]` / `TEST`           | the second stack word is the tested one          |
| 0x41074a  | `PUSH 0x173`                           | its error line                                    |
| 0x41074f  | `CALL FUN_00408090`                    | assert helper: returns its site in EAX           |
| 0x41075a  | `CALL FUN_00408a60`                    | the report against 0x6cc837                       |
| 0x410762  | `CALL FUN_00681e09`                    | exit(-1), does not return                         |
| 0x410769  | `MOV ECX,[EBP+8]` / `TEST` / `JNZ`     | the first word names the log                     |
| 0x410770  | `MOV ECX,0x6cc837`                     | a null one falls back to the empty file string   |
| 0x410775  | `LEA EDX,[EBP+0x10]`                   | the address of the third word (the varargs)      |
| 0x410778  | `PUSH EDX` / `PUSH EAX` / `PUSH 0x0`   | the three queue words                             |
| 0x41077c  | `XOR EDX,EDX`                          | EDX goes out cleared                              |
| 0x41077e  | `CALL FUN_00410340`                    | the log queue entry (RET 0xc pops its words)     |
| 0x410784  | `POP EBP` / `RET`                      | EAX keeps whatever the queue left                 |

So the queue runs with ECX = the named log or 0x6cc837, EDX = 0 and the stack
words 0, the format word and `&[EBP+0x10]`, the address of the caller's own third
slot where a varargs argument sits; EAX out is the queue's answer. A plain RET
leaves the three words for the callers to clean — `FUN_00407fc0` does exactly that
(`ADD ESP,0xc` after the call at 0x407fdc, passing ECX as the log and 0x6ffc58
(`"%s"`) as the format).

## The callers

XrefsTo on 2026-12-17 lists eight call sites: `FUN_00408900`, `FUN_00407fc0`,
`FUN_004080b0` (the trace line's flag-1 arm, runtime-support.md), `d2d_error_box`
at 0x408ca5, two in `FUN_0040b540`, two in `FUN_0040bcf0`.

## The oracle

`tools/emu/log_vprintf_to.py` hooks the queue (three stack words popped) and the
error trio; fixed cases cover a normal hand-off, the null-log fallback, a zero
format and both nulls together; random cases bend the three words and the scripted
queue answer. Six planted defects — the first word tested like the sibling's, the
fallback reaching the queue as 0, the varargs pointer aimed at the second word,
the value being the varargs word, a shifted error line and a dropped answer — each
diverge on a fixed case at both `--count 60` and `--count 1`. The post-call stack
holds the three uncleaned words: this oracle's callers do not clean inside the
callee either, so the expected ESP is the entry stack minus twelve.