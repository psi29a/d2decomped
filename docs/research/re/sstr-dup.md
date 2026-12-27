# Duplicating a string (`FUN_00414310`, SStrDup) — game.exe 1.14d

`FUN_00414310` (`0x414310..0x41435c`, 79 bytes, one stack word,
`RET 4`) is called from 12 sites, all string-table and stpl helpers
(names.tsv rows `0060dcb0` and `0060dd00` name it `SStrDup`):

```
00414310  PUSH EBP
00414311  MOV EBP, ESP
00414313  PUSH EBX
00414314  MOV EBX, dword ptr [EBP + 0x8]  ; the source
00414317  MOV EAX, EBX
00414319  NEG EAX
0041431b  SBB EAX, EAX
0041431d  JNZ 0x0041432d                  ; non-null source
0041431f  PUSH 0x57
00414321  CALL 0x0041c340                 ; assert, line 0x57
00414326  XOR EAX, EAX
00414328  POP EBX / POP EBP / RET 4       ; null: return 0
0041432d  PUSH ESI / PUSH EDI
0041432f  PUSH EBX
00414330  CALL 0x00413750                 ; strlen(source)
00414335  PUSH 0x0
00414337  PUSH 0x1f2
0041433c  MOV ESI, EAX
0041433e  PUSH 0x6ceef8                   ; ".\SOURCE\SSTR.CPP"
00414343  ADD ESI, 0x1
00414346  PUSH ESI
00414347  CALL 0x00413020                 ; alloc_checked(len + 1, file, line, 0)
0041434c  PUSH ESI
0041434d  MOV EDI, EAX
0041434f  PUSH EBX
00414350  PUSH EDI
00414351  CALL 0x0041d2a0                 ; copy len + 1 bytes
00414356  MOV EAX, EDI
00414358  POP EDI / POP ESI / POP EBX / POP EBP / RET 4
```

The allocation is asserted at `.\SOURCE\SSTR.CPP` line `0x1f2` and
the copy takes length + one bytes, terminator included; the new
block is the answer. A null source asserts at line `0x57` and
returns 0 without allocating.

## Oracle

`tools/emu/ss_dup.py` runs `FUN_00414310` as game.exe wrote it,
including `FUN_00413750`. The allocator `FUN_00413020` (four stack
words) returns a scripted block and logs its arguments; the copy
wrapper `FUN_0041d2a0` (three stack words) performs the copy and
logs its arguments; the assert `FUN_0041c340` (one stack word) logs
the line. Fixed cases cover a null argument, an empty string and a
string past one byte; random cases re-roll the string.
`--mutation-check` plants five defects in the model
(`alloc_size_no_plus_one`, `copy_len_no_plus_one`,
`assert_line_wrong`, `null_allocates` and `file_arg_wrong`).
Verified 2026-12-26: 200 cases at the default count, and
`--mutation-check` at the default count and at `--count 1` on seeds
777 and 4242, each mutant caught. No MPQs are read.

`source_storm.py` runs `FUN_00414310` inside its booted tables; this
oracle runs it on its own.
