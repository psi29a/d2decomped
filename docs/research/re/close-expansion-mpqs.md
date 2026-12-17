# SOURCE: the expansion-MPQ close — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `004fad70`, the
teardown of the optional archives that mpq-archives.md's table names
`CloseExpansionMpqs()` (Src/D2WinArchive.cpp). Read from the disassembly
(131 bytes, 0x4fad70..0x4fadf2, a plain `RET`); run by
`tools/emu/close_expansion_mpqs.py` (`--mutation-check`), which hooks the
Storm close wrapper as a recorder, writes the six handle globals per case
and reads the call list, the globals and the registers back after the run.
Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x4fad70 0x4fadf3`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fad70` | `close_expansion_mpqs` | No arguments, plain `RET`. The incoming ESI is pushed, then zeroed and restored at 0x4fadf1; EBX, EDX, EDI and EBP stay untouched. Six archive-handle globals are walked in the order 0x7d5628, 0x7d5610, 0x7d5614, 0x7d5604, 0x7d5618, 0x7d562c: a nonzero handle goes to the Storm close wrapper `FUN_005173ac` in ECX and the global is then set to 0, a zero handle skips both. EAX at the RET is what the last close call answered, or the incoming EAX when no handle was nonzero. 17 call sites in 10 functions (XrefsTo, measured 2026-12-17) | not compared with d2d yet |

## The globals

The five globals 0x7d5628, 0x7d5610, 0x7d5604, 0x7d5618 and 0x7d562c are
the handles `game_data_archives_open` (0x4faec0) stores; 0x7d5614 is the
expansion slot `video_archive_open` (0x4fad10, names.tsv) can write beside
0x7d562c (mpq-archives.md). The primary handles (0x7d561c, 0x7d5624,
0x7d5608, 0x7d560c and the rest) belong to `CloseAllMpqs` (0x4fae00), which
closes those eight first and then calls this function at 0x4faeac.

## The callers

`game_data_archives_open` calls it at 0x4faff0 when the weighed open set
answers zero (mpq-archives.md, "The optional archives"). The cinematic
wrappers call it before each video open: `cinematic_button_act02_start`
(0x434380 at 0x434383, and again at 0x43439a on the zero-answer road),
`cinematic_button_act03_start` (0x4343e0), `cinematic_button_act04_start`
(0x434440) and `cinematic_button_act04_end` (0x4344a0), each twice; the
unnamed wrappers `FUN_00434320` twice, `FUN_00434500` and `FUN_00434560`
once each, and `FUN_00482ef0` at three sites (0x482fdd, 0x483184,
0x4832cf). video-archive-open.md:28 calls it the video shutdown
the wrappers run first; src-frontier.md:34..37 documents the four named
wrappers.

## What the oracle pins

Sixteen planted model defects, each caught: the global order reversed, the
0x7d5614 slot skipped, the last slot skipped, only the first nonzero handle
closed, the null check dropped (a zero handle closed too), the global left
untouched after its close, the global zeroed before the close instead of
after, the close argument truncated to its low word, EAX left at 0, the
incoming EAX kept over the close answers, and ESI, EBX, EDI, EBP or EDX
taken as clobbered, plus the stack the RET pops. Fixed cases cover six
handles, alternating null and set slots, six nulls (no call), the first
slot only, the last slot only, the expansion slot only, one small handle in
six slots and one handle value repeated six times; 32 more are random.