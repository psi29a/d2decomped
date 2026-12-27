# Storm's error callback `FUN_00408660`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly of `0x408660..0x4088b0` with Ghidra headless (Disasm, 2026-12-21)
and cross-checked against the Ghidra decompile. crash-report.md:8 flags this
function and leaves it unread ("`FUN_00408660` (Storm's error callback) calls the
same functions; it was not read here"); this item reads it. The registration is
named elsewhere: `error_system_init` (`FUN_00408ce0`, names.tsv) hands it to Storm
through SErrSetBlizzardErrorFunction — `serr_set_blizzard_error`
(`FUN_0041c0e0`, names.tsv), which stores the pointer into `DAT_007790f8`; the
call site loads it from the data word at `0x408e9b`. The one in-game caller is
`error_class_report` (`FUN_00408900`, names.tsv): the call at `0x408a00` pushes
four dwords — NULL, 0, the source line number in ESI and 0 — with ECX pointing
at the formatted "reason" text at `[EBP+0xffffdffc]`.

```sh
cd tools/emu
.venv/bin/python storm_error_callback.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00408660` | `storm_error_callback` | Register + stack, callee-cleaned: ECX carries the summary text pointer; four stack arguments hold an array of file paths, its count, a line number and a flag byte; the routine removes those four words itself with `ret 0x10`. Gates on `InterlockedIncrement(DAT_007076bc) == 0`: any other answer takes the re-entrant exit — `DAT_0074f0c8` to 0 (the crash-handler flag of runtime-support.md), the counter back down, the report object destroyed, and 0 returned. Otherwise `DAT_0074f0c8 = 1`, `FUN_00401100("Crash.txt")` opens the report; a failed open takes the same re-entrant exit path with the flag cleared. On success it writes the header (`FUN_00407a80`) and lines through `FUN_00401380` in the order crash-report.md item 2 names — `<Inspector.Summary:>` around the ECX text, `<Inspector.LineNumber>%u` when the line number is above 0, `<Inspector.Assertion:>`, the current thread id (`GetCurrentThreadID` via `0x6cc20c`) with its stack dump, the assertion close tag, then `Registers:`/dump and `Threads:`/dump. Each array entry is attached by copy (`FUN_00401220(path, 1)`) and `FUN_004011f0` closes the file. A 0x54-byte request block is zeroed, its word 0 loads `DAT_0074d86c` (the error-report record text from error_system_init), bit 0 of the flags word goes in when the flag byte is nonzero, and up to 16 pointers to 0x400-byte stack chunks starting at `[EBP-0x4010]` go into the +0x10 slots while a count builds at +0x50 — the chunk count comes from the word the thread dump wrote. `FUN_00401790` runs the reporter on it, its result is stashed in BL, `DAT_0074f0c8` clears, the counter goes down and the object dies; the reporter's result returns | d2d replaces Storm error reporting with its own (replaced.tsv, runtime-support.md); this oracle pins the game side |

## The disassembly

```text
00408697 ECX=&[EBP+0xffffb7e4] / CALL 401070   ; report object ctor (init_sparse_fields_808)
004086a7 PUSH 7076bc / CALL [6cc208]           ; InterlockedIncrement
004086b2 CMP EAX,0 / JZ 0x4086e0               ; re-entrant when nonzero:
         re-entrant exit at 0x4086b6: [74f0c8]=0 / CALL [6cc204] (InterlockedDecrement) /
         guard=-1 / CALL 4010d0 (destroy object) / return 0
004086e0 PUSH 6cd1c0 ("Crash.txt") / [74f0c8]=1 / CALL 401100 / TEST AL,AL / JZ re-entrant exit
00408704 CALL 407a80                           ; the header (crash-report.md item 1)
00408716 PUSH ESI(ECX summary text) / PUSH 6cd1e8 ("<Inspector.Summary:>\n%s\n<:...>\n") /
         PUSH &obj / CALL 401380               ; Line(obj, fmt, summary)
00408721 [EBP+0x10] > 0: PUSH EAX / PUSH 6cd1cc ("<Inspector.LineNumber>%u\n") / CALL 401380
00408746 PUSH 6cd170 ("<Inspector.Assertion:>\n") / CALL 401380
0040874e CALL [6cc20c]                         ; GetCurrentThreadID -> ESI
00408754 stack words 0/1/4 + obj + 407980 (line callback) / ECX=tid, EDX=0 / CALL 403070 ; StackDump
0040877c PUSH 6cd158 ("<:Inspector.Assertion>\n") / CALL 401380
0040878d PUSH 6cd14c ("Registers:\n") / CALL 401380 / CALL 4032f0 (RegisterDump, ECX=tid) /
         PUSH 6cd140 ("Threads:\n") / CALL 401380 / ECX=407980, EDX=obj, ESI pushed / CALL 403a20
004087d0 attachment loop: for count [EBP+0xc] entries of the array at [EBP+8]:
         PUSH 1 / PUSH entry / ECX=&obj / CALL 401220                  ; attach a copy
004087fd CALL 4011f0                           ; close the file
00408802 memset([EBP+0xffffb790], 0, 0x54) / EDX=[74d86c] -> [obj_rec+0]
0040881b [EBP+0x14] != 0: OR 1 into [obj_rec+0xc]                      ; flags bit 0
00408832 EDX=[EBP+0xffffbfec] (chunk count from the thread dump) / loop i<min(max(EDX,0),16):
         slot[i]=[obj_rec+0x10+4i]=&[EBP-0x4010+i*0x400] / [obj_rec+0x50]++
0040886e EDX=obj_rec / ECX=&[EBP+0xffffb7ec] / CALL 401790 (the reporter) / BL=result
0040887a [74f0c8]=0 / CALL [6cc204] / guard=-1 / CALL 4010d0 / return BL
```

## What it does

This is Storm's error callback — the function `error_system_init` installs as
the Blizzard error function at startup and `error_class_report` calls when a
reported failure wants a crash report. It receives the summary text in ECX, an
array of extra file paths with its count, a source line number and a flag byte.

The first thing it does is take the entry counter: only
`InterlockedIncrement(&DAT_007076bc)` answering 0 — that is, the counter going
from −1 to 0 — runs the body; a nested call sees any other answer, clears the
crash-handler flag `DAT_0074f0c8`, decrements the counter back and returns 0. A
report in flight therefore cannot report itself again.

The body sets `DAT_0074f0c8 = 1` before it opens `Crash.txt` through
`FUN_00401100`; a failed open unwinds the same way the re-entrant call does,
leaving the flag back at 0 and answering 0. On success the crashy header
(`FUN_00407a80`) is written, then the summary line — `<Inspector.Summary:>`
wrapped around the caller's text — through `FUN_00401380`, the source line
number when it is above 0, the assertion opening tag, and the current thread's
own report — its id from `GetCurrentThreadID` and its stack dump, the assertion
closing tag, the register dump and the dumps of the remaining threads.

Each path in the caller's array is attached to the report as a copy
(`FUN_00401220(path, 1)`) and the file closes (`FUN_004011f0`). The function
then builds the 0x54-byte reporter request of crash-report.md item 5: word 0
gets `DAT_0074d86c` (the error-report record text `error_system_init` fills),
flag bit 0 goes in when the caller's flag byte is nonzero, and up to sixteen
pointers to the 0x400-byte stack chunks that start at `[EBP-0x4010]` — the
region the dumps wrote into — are stored with a count, the number of chunks
coming from the word the thread dump left behind. `FUN_00401790` runs the
reporter on that block; its result is kept in BL while `DAT_0074f0c8` clears,
the counter goes back down and the report object is destroyed, and the
reporter's answer is returned.

## The oracle

`tools/emu/storm_error_callback.py` runs the real code with the report object
stack-allocated in its frame at `[EBP-0x481c]`, while the summary text,
attachment strings and attachment array are heap-allocated; each helper is
hooked: `init_sparse_fields_808`,
`InterlockedIncrement`/`InterlockedDecrement`/`GetCurrentThreadID` through their
import slots (the counter value is scripted per case, so the re-entrancy gate
and its decrement are exercised), `FUN_00401100` (scripted open success or
failure), the header, each `FUN_00401380` line (recorded as format plus its
argument), the stack/register/thread dumps — the thread dump also writes the
scripted chunk-count word into the frame — `FUN_00401220`, `FUN_004011f0`,
`FUN_00401790` (reading the request block it is handed: word 0, the flags and
count words and the chunk-pointer deltas, answering a scripted result) and the
destructor. The run reads back `DAT_007076bc` so the entry counter's write-back
is compared too. Ten fixed cases plus 80 random ones pass; `--mutation-check`
plants 12 model bugs — the re-entrancy gate inverted, a failed open ignored,
the line-number gate inverted, one attachment one count off, the register and
thread blocks traded places, the file closed before the attachments are taken,
the reporter's flag bit set even for a zero flag byte, the sixteen-slot
chunk cap dropped, the chunk pointers one dword off base, the closing
decrement skipped, the reporter's result lost on the way out and the thread
dump skipping nothing — and catches each one (the mutation run also passes at
`--count 1`).