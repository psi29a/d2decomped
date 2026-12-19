# FUN_00624780 — `log_line_format`

The line formatter of the log family. It reads six stack words plus a custom
convention that `call_624780_word_shuffle` (names.tsv row 006248b0, oracle
`tools/emu/call_624780_word_shuffle.py` from commit dae0fd545) pins down: word 5
arrives in EBX, word 7 in ECX and the address of word 8 in EDX, while words 0-4
and 6 ride the stack; `RET 0x18` cleans them. The two call sites `XrefsTo
0x624780` measured on 2026-12-19 are `log_line_locked` (FUN_006248e0, call at
0062491c — collision.md's "the log line": it runs the function inside the
critical section 0x96ca30 while a gate word is set, and its one known user
FUN_00580a70 logs `"StartModeID: Bad Target"`) and the shuffle itself (call at
006248d5). The time prefix formats through the same helpers as the sibling
`localtime_stamp_append` (FUN_00624740, localtime-stamp.md): `GetLocalTime` via
the IAT word `[0x6cc1d4]`, then `FUN_00413a40` with `"%02u:%02u:%02u.%03u\t"` at
`0x6e8fec`. runtime-support.md line 121 describes the wrapper pair: both
0x413a40 and 0x413a80 assert through FUN_0041c340 on a zero buffer or format and
then run FUN_00413a00; their plain `RET` forms were re-measured with Disasm for
this page, as were `_fwrite` (0x684449), `_fflush` (0x688927) and
`__security_check_cookie` (0x681a48). This page does not trace past those
entries, so the reading below stays mechanical.

## The disassembly (0x624780..0x6248a9)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x624780..0x6247b3 | `PUSH EBP`/`MOV EBP,ESP`/`SUB ESP,0x214`; the canary `[0x749de0]^EBP` is stored at `[EBP-4]`; word 0 goes to `[EBP-0x1FC]`, ECX (word 7) to `[EBP-0x200]` and EDX (the address of word 8) to `[EBP-0x204]`; `CMP dword [0x96ca4c],0` | the three saves run on both gate outcomes; the zero gate jumps straight to the shared tail at 0x62489c and nothing else happens |
| 0x6247b5..0x6247f5 | `PUSH ESI`/`PUSH EDI`; `CALL [0x6cc1d4]` fills the block at `EBP-0x214` (GetLocalTime, stdcall); four `MOVZX` reads take hours/minutes/seconds/milliseconds from its +8..+14 words; `CALL 0x413a40` with dst = `EBP-0x1F8`, size 500 and the seven pushes `ms, s, m, h, fmt, 500, dst` | the time prefix: a 500-byte frame buffer starting just below the saved EBP, formatted first |
| 0x6247fa..0x624824 | the stamp's return value n1 forms `LEA EDI,[EBP+n1-0x1F8]` and `ESI = 500-n1`; nine pushes carry dst, size, `0x6e9004`, then `[EBP+0xc]`, `[EBP+0x10]`, `[EBP+0x14]`, `[EBP+0x18]`, EBX and `[EBP+0x1c]` — the varargs in memory order are words 1, 2, 3, 4, the EBX word (the `%.50s` conversion) and word 6; `CALL 0x413a40` | the payload segment: `%01lu\t%01lu\t%01lu\t%02lu\t%.50s\t%.5lu\t`, written right after the time prefix, skipping the stream word and taking word 5 from the register |
| 0x624829..0x624847 | the saved EDX/ECX words reload; `ADD ESP,0x40` pops the sixteen argument words of both stamp calls; `CALL 0x413a80` with dst = buffer+n1+n2, size `(500-n1)-n2`, x = word 7's value and y = word 8's address | a third formatter over the two saved register words; the 0x40 skip only balances because each wrapper returns with a plain `RET` |
| 0x62484a..0x624867 | `ADD EDI,EAX`, `ADD ESP,0x10`, then `ADD EDI,-1` and a do/while that steps forward while the next byte is non-zero — it lands on the NUL the third call left; `MOV DX,[0x6ffcb0]` (the image holds `0a 00`: a newline pair) is stored over it | the line end: the two bytes from the global replace the terminating NUL, so the output carries its own newline |
| 0x62486a..0x624897 | `LEA EDX,[base+1]`; a loop from the buffer base reads bytes while non-zero and increments EAX before each test; `SUB EAX,EDX` gives L; pushes are word 0 (the stream), 1, L and the base into `CALL 0x684449` (`_fwrite`), then word 0 again into `CALL 0x688927` (`_fflush`); `ADD ESP,0x14` | because the loop steps past the NUL before testing it, L counts through the stored newline: L = n1+n2+n3+1; a line of three empty pieces still writes one byte |
| 0x62489c..0x6248a9 | `MOV ECX,[EBP-4]`; `XOR ECX,EBP`; `CALL 0x681a48`; `MOV ESP,EBP`/`POP EBP`/`RET 0x18` | the shared tail of both paths: re-XORing the stored canary hands the check helper the raw cookie value; the function pops its six words itself |

Three facts pin the model. First, the stack accounting: `ADD ESP,0x40`,
`0x10` and `0x14` exactly undo the pushes only with plain-`RET` callees — a
model that gives any wrapper or `_fwrite`/`_fflush` callee-side cleanup lands
the frame words in the wrong places. Second, the length loop's increment-before-
test makes the written count include the stored terminator byte (n1+n2+n3+1);
a model that forgets the newline stores one byte short, and the image word at
`0x6ffcb0` is read, not assumed. Third, the gate skips the body only: the three
frame saves and the canary exchange run on both paths, and the epilogue's
reload-and-re-XOR means final ECX is the raw cookie value whichever path ran.

## The oracle

`tools/emu/log_line_format.py` replays the function under Unicorn against a
planted 0x214-byte filler region below the entry ESP and a scripted gate word at
`DAT_0096ca4c`. `GetLocalTime` runs as a slot replacement that records the block
it was handed, writes the case's date half plus four time fields and returns
`(1, 1)` — stdcall cleanup included, as localtime_stamp_append.py does. Both
`0x413a40` calls arrive at one hook that tells them apart by their format
argument; `0x413a80`, `_fwrite`, `_fflush` and `__security_check_cookie` run as
hooks taking no stack words (each measured plain `RET`). Each formatter script
writes its case's filler bytes plus a trailing NUL and returns the scripted
length, so the two scans run over modelled content and their results stay
predictable. Eight fixed cases cover both gate outcomes, zero-length segments in
the middle or everywhere, long pieces inside the cap and words at their widest
values; random draws extend to the default count of 60. A case compares the call
log (each dst, size, format pointer and vararg), the 532 frame bytes under
the entry ESP — canary slot, the three saved words, the time block, the segment
contents and the stored newline pair — the six exit registers, and final ESP
against BASE. Twelve planted model defects are each caught by that run at the
default count and at `--count 1` (2026-12-19): the rotated time fields, the
stream word read as the first stamp's size, the EBX word traded with word 6, the
two saved words reversed in the third call, a budget that forgets its
predecessor, the write length losing the newline, the sixth word used as the
stream, the flush logged before the write, a carriage-return terminator pair,
the zero gate running the body, an un-XORed canary slot and unstored save words.