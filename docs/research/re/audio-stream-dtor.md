# SOURCE: audio stream destructor — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited` on 2026-12-17
(`python3 tools/gaps.py`): `004199a0` (172 bytes) — source column SOURCE,
`SOURCE/SFILE.CPP` line 521, cited at names.tsv:125 (the
`sfile_request_release` row, which runs it on the stream reference at
`[req+0x30]`), storm-file.md:202, storm-file.md:245, storm-file.md:281 and
storm-file.md:288. storm-file.md:245 reads it as "ECX = stream, the
destructor. Drops the reference of the file at +8 (+0x144; at 0 `FUN_00419070`
and free). Releases (slot +8) the buffer object at +0x3c when +0x44 is set.
Unlinks the stream." The queue item that brought it here is BK736. Re-check
with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x4199a0 0x419a4c /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004199a0` | `audio_stream_dtor` | 172 bytes, bare `RET`, the stream in ECX. An SEH frame opens (state word -1, zeroed at `0x4199cf`, handler `0x6c9e98`, the previous `FS:[0]`, the pushed ECX rewritten with the stream, ESI/EDI, the cookie at `0x749de0` XORed EBP). The file at +8 drops its count +0x144; at 0 the teardown `FUN_00419070` runs and `FUN_00412650` frees the file with the tag `0x6cc824`. The buffer at +0x3c goes through its vtable slot +8 (ECX the vtable, the buffer pushed as the stack word) when the +0x44 gate is set. The stream unlinks itself from its list (next at +0 gates, encoded previous at +4: slot `~C` when signed-negative else `stream + C - [P+4]`; the slot takes P, `[P+4]` takes C, both stream words clear), restores `FS:[0]` and pops ECX from the cookie slot. `XrefsTo 0x4199a0` on 2026-12-17 lists five call sites, `0x419a56`, `0x419bb4`, `0x419fdf`, `0x41a086` and `0x41aa3a`; the callers free the stream block themselves. `tools/emu/audio_stream_dtor.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md).

## `FUN_004199a0` (`audio_stream_dtor`)

172 bytes, `0x4199a0..0x419a4b`, `55 8b ec 6a ff 68 98 9e 6c 00 64 a1 00 00
00 00 50 51 56 57 a1 e0 9d 74 00 33 c5 50 8d 45 f4 64 a3 00 00 00 00 8b f1
89 75 f0 8b 7e 08 85 ff c7 …` (read from the PE image at the file offset of
`0x4199a0`, 2026-12-17):

```
004199a0  PUSH EBP                       ; the frame base
004199a1  MOV EBP,ESP
004199a3  PUSH -0x1                      ; the SEH state word
004199a5  PUSH 0x6c9e98                  ; the scope table
004199aa  MOV EAX,FS:[0x0]               ; the previous chain word
004199b0  PUSH EAX
004199b1  PUSH ECX                       ; the stream, rewritten below
004199b2  PUSH ESI
004199b3  PUSH EDI
004199b4  MOV EAX,[0x00749de0]           ; the security cookie
004199b9  XOR EAX,EBP
004199bb  PUSH EAX
004199bc  LEA EAX,[EBP + -0xc]           ; the frame registers at the chain head
004199bf  MOV FS:[0x0],EAX
004199c5  MOV ESI,ECX                    ; ESI = the stream
004199c7  MOV dword ptr [EBP + -0x10],ESI ; the pushed ECX slot takes the stream
004199ca  MOV EDI,dword ptr [ESI + 0x8]  ; EDI = the file the stream holds
004199cd  TEST EDI,EDI
004199cf  MOV dword ptr [EBP + -0x4],0x0 ; the state word is zeroed here
004199d6  JZ 0x004199f7                  ; no file: the buffer stage
004199d8  ADD dword ptr [EDI + 0x144],-0x1 ; drop the file reference
004199df  JNZ 0x004199f7                 ; still referenced: keep it
004199e1  MOV ECX,EDI
004199e3  CALL 0x00419070                ; sfile_handle_teardown (names.tsv)
004199e8  PUSH 0x0
004199ea  PUSH -0x1
004199ec  PUSH 0x6cc824                  ; the "delete" tag
004199f1  PUSH EDI
004199f2  CALL 0x00412650                ; SMemFree(file, "delete", -1, 0)
004199f7  MOV EAX,dword ptr [ESI + 0x3c] ; the buffer object
004199fa  TEST EAX,EAX
004199fc  JZ 0x00419a0c                  ; no buffer: the unlink
004199fe  CMP dword ptr [ESI + 0x44],0x0 ; the release gate
00419a02  JZ 0x00419a0c
00419a04  MOV ECX,dword ptr [EAX]        ; the vtable
00419a06  MOV EDX,dword ptr [ECX + 0x8]  ; slot +8, the release
00419a09  PUSH EAX                       ; the buffer, the release's stack word
00419a0a  CALL EDX
00419a0c  MOV EDX,dword ptr [ESI]        ; P = the next of the stream's link
00419a0e  TEST EDX,EDX
00419a10  JZ 0x00419a3b                  ; unlinked from no list: the epilogue
00419a12  MOV ECX,dword ptr [ESI + 0x4]  ; C = the encoded previous
00419a15  TEST ECX,ECX
00419a17  JGE 0x00419a1d
00419a19  NOT ECX                        ; negative: the slot is ~C
00419a1b  JMP 0x00419a24
00419a1d  MOV EAX,ESI
00419a1f  SUB EAX,dword ptr [EDX + 0x4]  ; else the slot is stream + C - [P+4]
00419a22  ADD ECX,EAX
00419a24  MOV dword ptr [ECX],EDX        ; the slot takes P
00419a26  MOV EAX,dword ptr [ESI]        ; EAX = P again
00419a28  MOV ECX,dword ptr [ESI + 0x4]  ; ECX = C
00419a2b  MOV dword ptr [EAX + 0x4],ECX  ; [P+4] takes C
00419a2e  MOV dword ptr [ESI],0x0        ; the link pair clears
00419a34  MOV dword ptr [ESI + 0x4],0x0
00419a3b  MOV ECX,dword ptr [EBP + -0xc] ; the previous FS:[0]
00419a3e  MOV dword ptr FS:[0x0],ECX
00419a45  POP ECX                        ; pops the cookie slot, not the stream slot
00419a46  POP EDI
00419a47  POP ESI
00419a48  MOV ESP,EBP
00419a4a  POP EBP
00419a4b  RET                            ; cleans no stack word
```

The unlink is the idiom this cluster shares (the same formula at
`0x41a020`'s request link, names.tsv:125): a link holds a next and an encoded
previous, the previous resolves to `~C` when it is signed-negative and to
`stream + C - [P+4]` otherwise, the next is stored at the resolved slot, the
encoded previous is copied into `[P+4]` and both stream words clear. The
stream's link words are the ones the constructor zeroes and links
(storm-file.md:244, `FUN_00419700`, the `.?AUAUDIOSTREAM@@` record).

## Helpers

- The file teardown (`FUN_00419070`, `sfile_handle_teardown` in names.tsv):
  fastcall with ECX = the file record, plain `ret`. The names.tsv row reads
  it as CloseHandle when +0x110 is not -1, the +0x12c/+0x138 frees, the
  archive count drop at +0x148 and the list unlink. Here it runs only when
  the +0x144 count reaches 0, and the free follows it unconditionally in the
  same branch.
- The free (`FUN_00412650`, SMemFree, no names.tsv row; the rows above cite
  it as the tagged free): four stack words here — the file, the tag
  `0x6cc824` ("delete" in the rows of this cluster), -1 and 0.
- The buffer release: a virtual call, not a game.exe address — the vtable is
  read from the buffer at +0x3c into ECX and slot +8 carries the target, called
  with the vtable in ECX and the buffer as a stack argument. storm-file.md:245 is the only reading
  on record ("Releases (slot +8) the buffer object at +0x3c when +0x44 is
  set"); no names.tsv row names the buffer class.

## Globals

The frame reads the security cookie at `0x749de0` (`0xbb40e64e` in this
image) and pushes the scope-table word `0x6c9e98`; the chain head `FS:[0]`
is saved and restored. No data global is read or written: the file count,
the buffer gate and the link words live in the stream and the file records
the caller hands over.

## Registers at the `RET`

EAX is the buffer (`[stream+0x3c]`, reloaded at `0x4199f7` on the path past
the file drop) when no release and no unlink ran, the release's answer when
the release ran, and P (`[stream]`, reloaded at `0x419a26`) when the unlink
ran. ECX is the cookie XOR EBP: `POP ECX` at `0x419a45` pops the cookie
slot, the last push, and the stream word at `[EBP-0x10]` stays in the frame. EDX is P as well — `0x419a0c` reloads it on the path past the
release, and it is 0 when the stream carried no link. EBX is untouched (the
entry value); ESI and EDI come back as they went in (pushed at
`0x4199b2`/`0x4199b3`, popped at `0x419a46`/`0x419a47`); EBP as it went in;
ESP lands on the entry value, the bare `RET` popping the return word.

## The callers

`XrefsTo 0x4199a0` on 2026-12-17 lists five sites: `00419a56 -> 004199a0`
in `FUN_00419a50`, `00419bb4 -> 004199a0` in `FUN_00419b90`,
`00419fdf -> 004199a0` in `FUN_00419f30`, `0041a086 -> 004199a0` in
`FUN_0041a020` (`sfile_request_release`, names.tsv) and `0041aa3a ->
004199a0` in `FUN_0041a990`. storm-file.md:281 groups
`FUN_00419a50` with the teardown cluster ("ECX = record, stack flags
(ret 4): run the archive close `FUN_00418a50`, file teardown
`FUN_00419070`, stream destructor `FUN_004199a0` or request destructor
`FUN_0041a020`, then free the record (tag delete) when flags bit 0 is
set") and storm-file.md:288 groups `FUN_00419b90` with the list destroyers
("ECX = list, stack record (ret 4): destroy … and free a stream / request;
returns the next item or 0").

The windows read on 2026-12-17 agree, and each caller frees the stream block
itself after the destructor answers — the destructor frees the file and
releases the buffer, the stream record stays the caller's:

- `FUN_00419a50` (`0x419a50..0x419a78`, `ret 4`): ESI = ECX, the stream;
  the destructor runs, then the stack flag's bit 0 (`[ebp+8]` tested at
  `0x419a5b`) with a non-null ESI frees the stream through `FUN_00412650`
  (words: the stream, `0x6cc824`, -1, 0); the answer is ESI.
- `FUN_00419b90` (`0x419b90..0x419bcd`, `ret 4`): ESI = the stack record
  (`[ebp+8]`), or the list at ECX+4 when the record is null; the next word
  at `[that+4]` becomes the answer when it is positive and 0 otherwise
  (`SETLE`/`AND` at `0x419ba8`..`0x419bb0`); the destructor runs on ESI and
  the stream is freed with the tag `0x708408` and -2; the answer is the next.
- `FUN_00419f30` (window `0x419fc0..0x419ffd`): the storm-file.md:247 row —
  it unlinks each stream with the shared formula, drops its count +0x4c and
  at 0 runs the destructor here and frees the stream (tag `0x6cc824`, -1,
  0), looping until the walk meets its start.
- `FUN_0041a990` (window `0x41aa11..0x41aa60`): the same shape — inline
  unlink, count +0x4c drop, destructor and free at 0, the loop stepping
  ESI = EBX until it meets EDI; names.tsv's `sample_close_stream`
  (`00515e40`) cites it as the open-stream close. The function itself is
  read in sfile-close-open-streams.md and verified by
  tools/emu/sfile_close_open_streams.py (2026-12-19).
- `FUN_0041a020` (`sfile_request_release`, window `0x41a071..0x41a09a`):
  EDI = `[req+0x30]`, the request's stream reference; the count +0x4c drops,
  at 0 the destructor runs and the free follows (tag `0x6cc824`, -1, 0);
  then the request unlinks its own queue link.

## Reproducing

```
cd tools/emu && .venv/bin/python audio_stream_dtor.py --exe /path/to/game.exe --mutation-check
```

40 cases and 45 planted defects, 12 of the cases fixed: the no-file/no-buffer/
no-link shape, the release alone, the unlink with a positive and with a
negative previous, the teardown and free alone, the drop with release and
unlink, the four-step shape with the stages taken in order, the flag-zero buffer,
the count wrapping from 0, the release with the unlink, the flag set with no
buffer, and the flag-zero buffer into the negative unlink. The oracle hooks
the teardown and the free as recorders, registers a stub slot for the
release (the fake vtable's slot +8 points at it; ECX holds the vtable and the buffer is the one stack word),
and runs game.exe's own code for the body over the stream, file, buffer,
vtable, link and slot blocks in scratch heap. It claims the frame words
(including the state word zeroed at `0x4199cf` and the stream rewritten into
the pushed-ECX slot), the `FS:[0]` chain and its restore, the chain word the
calls see, the three stages' triggers and words, the unlink, the residual
stack words the calls leave below the frame, and the registers the `RET`
keeps. Runs on 2026-12-17: the default count answers `ok: 40 cases` with 45
mutants caught, and `--count 1` answers `ok: 1 cases … (1 of them fixed)`
with 45 mutants caught as well.
