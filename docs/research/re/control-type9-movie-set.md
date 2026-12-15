# SOURCE: the type 9 control movie set — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `00506910`, a setter
for the control kind frontier-ring.md lists as the type 9 controls
(`control_type9_pair_store`, `control_type9_video_frame`,
`control_type9_run_callback`). Read from the disassembly (126 bytes,
`RET 0xc`) and its callees; run by `tools/emu/control_type9_movie_set.py`
(`--mutation-check`), which hooks each callee, records the words it is handed
and reads the byte at 0x87e964 back after the run. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x506910 0x50698d`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00506910` | `control_type9_movie_set` | Three stack arguments: the control record, the name and a kind word. The control's first dword must be 9 or the internal error path runs at line 0x53. `_strncpy` puts 0x100 bytes of the name at control +0x40, `FUN_004f5e80` closes the video record at +0x140, `FUN_004f5e00` opens it with that name, the record and the kind word, a second `_strncpy` puts 0x104 bytes of the name into the buffer at 0x87e860 and the low byte of the kind word goes into the byte at 0x87e964. The answer is 1. Two callers (XrefsTo via analyzeHeadless, measured 2026-12-15): `FUN_00446b70` at 0x446c3a and `control_type9_video_frame` at 0x506aea | not compared with d2d yet |

## The callees

`FUN_00687330` is the CRT `_strncpy` chat.md names, called here twice with the
caller clearing the words afterwards. `FUN_004f5e80` and `FUN_004f5e00` are
names.tsv's `renderer_video_closeslot` and `renderer_video_openslot`, the
video slot pair gdi-driver.md "Videos" reads: the close takes the record in
its one stack word and calls driver slot `+0x48`, the open takes name, record
and kind on the stack and calls slot `+0x40`, which that doc gives as
"ECX the file name, EDX the record, the stack argument the kind". Both go
through the driver table at `0x7c8cc0` and take its internal error path when
that pointer is null.

The buffer at 0x87e860 is the one `control_type9_video_frame` reads back
(XrefsTo via analyzeHeadless, measured 2026-12-15), and 0x87e964 is the dword right after it, so the
kind byte sits at its end.

## What the oracle pins

The `--mutation-check` run (`tools/emu/control_type9_movie_set.py --mutation-check`, run 2026-12-15)
prints one `caught` line per planted model defect, each caught: the kind guard dropped or
reading the dword at +4, the guard's line, report text or call-site address
wrong, the exit code 0 instead of -1, the error path returning instead of
exiting, the first copy given the video record as its destination, the control
as its source or 0x104 as its length, that copy dropped, the close dropped or
given the record after +0x140, the open given the name argument in place of
the control's own field, the record after +0x140 in place of the record, a
zero kind, dropped or run before the close, the buffer copy dropped or given
the other length, the kind byte read at the following address or left at its
seed, the answer 0 instead of 1 and the three stack words left on the stack.
Fixed cases cover a Smacker kind, a still kind, a word whose high byte the
store drops, a zero kind word, a control of kind 8 and of kind 0 and one
whose +4 carries the kind as well; the rest up to `--count` are random (the run also prints the
case total).

Two details the cases pin through the real code: the two copies take different
lengths, 0x100 into the control and 0x104 into the global buffer, and the kind
reaches the driver as a whole word while the byte at 0x87e964 keeps only its
low byte.