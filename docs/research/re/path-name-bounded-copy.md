# FUN_00404010 — `path_name_bounded_copy`

Traced 2026-12-18 with tools/emu/path_name_bounded_copy.py. 150 bytes of
body, `0x404010..0x4040a5`, plus the `RET 0x4` at `0x4040a6` (function range
`0x404010..0x4040a8`; the gaps-row size excludes the alignment gap). XrefsTo found one call
site: the crash report's attachment builder FUN_00401220 at 0x4012cb, which
passes the path in EAX/EDI, a capacity bound computed from its frame arithmetic
in EBX and a pointer into the name buffer on the stack; AL=0 branches to the
failure exit at 0x401302, otherwise the file is copied with FUN_00404450.
crash-report.md:99 describes this function as "the part after the last `/`,
`\` or `:`, copied with a bound; returns whether it fitted", and records that
the sister FUN_00403fa0 answers empty when the path has no separator (:182).

## Disassembly (0x404010..0x4040a8)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 00404010..19 | `PUSH EBP/ESI/EDI` / `MOV EDI,EAX` / `PUSH 0x2f` / `PUSH EDI` | the frame and saved registers; the path pointer moves to EDI and is pushed as the search's string argument |
| 0040401c..3b | `CALL 0x682990` / `ADD ESP,8` / `TEST` / `JBE` (first time), `CMP EAX,ESI` / `JBE` after | the library `_strrchr` (decompilation at 0x682990: the VS2005 CRT search, a pointer loop answering NULL when absent) runs for '/', then '\'; a found answer replaces the best-so-far ESI only when it lies further into the string |
| 0040403f..50 | the same shape for 0x3a (':') | three searches; ESI ends as the furthest of the three — the last separator in the string |
| 00404054..58 | `TEST ESI,ESI` / `JZ 0040405b` / `LEA EDI,[ESI+1]` | a found separator moves the name's start past it; when no separator exists EDI stays at the path start and the whole path is the name |
| 0040405b..69 | `TEST EBX,EBX` / `MOV EDX,[EBP+8]` / `MOV EAX,EDI` / `JZ` tail / `LEA ESI,[EBX-1]` / `JZ 00404089` | the bound n comes in EBX and the destination from the stack word; n=0 skips the copy entirely (the destination stays untouched), n=1 goes straight to the terminator write |
| 00404070..83 | `MOV CL,[EAX]` / `MOV [EDX],CL` / both advance / NUL test / `SUB ESI,1` / `JNZ` loop / exhausted → `JMP 00404089` | copies at most n-1 characters; the source NUL ends the copy early with the counter still above zero, and running the counter out jumps to the terminator store |
| 00404085..8c | `TEST ESI,ESI` / `JNZ 00404099` / `MOV byte ptr [EDX],0` | a single NUL lands at the copy's stop, written by the loop when the source ended within the bound or here when the bound cut it short |
| 00404090..97 | `MOV CL,[EAX]` / `ADD EAX,1` / `TEST` / `JNZ` loop | skips to the string's real end regardless of where the copy stopped, so the length below is the whole name's |
| 00404099..a6 | `SUB EAX,EDI` / `SUB EAX,1` / `CMP EAX,EBX` / `POP EDI/ESI/EBP` / `SETC AL` / `RET 4` | name length against the bound; the answer is the carry (the name fits when strictly shorter) and EAX's bits above the low byte keep the length's upper bits through |

## Reading

The three constants are the separators of a Windows path — '/', '\\' and ':'
(drive letters) — and taking the furthest `_strrchr` answer picks the last one,
matching crash-report.md:99's description. The no-separator behavior is the
distinction that sister documents: this function copies from the path start
(the whole path), while FUN_00403fa0 answers empty there (crash-report.md:182);
the oracle pins both halves of that difference in its first case.

The copy has the strncpy_s shape: n-1 characters maximum, then one NUL at the
stop, and the rest of the destination is left alone. The answer separates "it
fitted" (name strictly shorter than the bound) from truncation — a name exactly
as long as the bound does not fit — and because `SETC AL` writes only the low
byte, a long name leaves its length's upper bits in EAX; at 300 characters that
is visible as 0x101 rather than 1, which the oracle checks on both sides.

In the caller, the capacity comes from `(EBP-4) - &slash` — the space left in
the report's frame buffer — so a long name truncates and the builder takes its
failure exit; the file copy only runs when AL is non-zero (crash-report.md:99,
the call site read at 0x4012b6..0x4012db).

## Oracle

    cd tools/emu && .venv/bin/python path_name_bounded_copy.py --exe /path/to/game.exe --mutation-check

No hooks: `_strrchr` runs as game.exe's own library code over the planted
string, so the search itself is part of what gets verified. The path
(NUL-terminated), the bound and a destination filled with 0xaa are planted per
case; the model replays the search (the last index of each separator, furthest
wins) and the copy's regimes — a short name copies it plus its NUL, a name of
at least bound-1 characters truncates to bound-1 plus the tail's NUL, bound 0
touches nothing, bound 1 writes only a NUL — then predicts the whole
destination. Fixed cases cover a path with no separator, a ':' after an earlier
'/', a trailing separator (an empty name), the exact bound-1 length, one
character past it and a name exactly as long as the bound, a 300-character
name whose length has upper EAX bits, bound 0 and bound 1; random cases
re-roll the path from a separator-carrying alphabet with bounds around its
length. Nine planted defects — `separator_set_incomplete`,
`first_separator_wins`, `no_separator_copies_nothing`, `start_off_by_one`,
`off_by_one_bound`, `tail_nul_skipped`, `fits_uses_le`, `zero_limit_writes_nul`
and `eax_upper_bits_zeroed` — each diverge on a fixed case, so each is caught
at the default count and at `--count 1`. The observables are the destination
bytes after the call, EAX, the two callee-saved registers ESI/EDI (restored on
the function's single exit) and ESP.