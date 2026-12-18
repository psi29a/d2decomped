# SOURCE: sfile archive close — game.exe 1.14d

Row `00418a50` (208 bytes) of `build/gaps/functions.tsv` carried status
`cited` on 2026-12-18 (`python3 tools/gaps.py`): module SOURCE, file
`SOURCE/SFILE.CPP`, five callers, eleven callees. The five cites are the
scripted-function list at storm-file.md:31 ("archive close
`FUN_00418a50`"), the `sfile_handle_teardown` row at storm-file.md:100 and
names.tsv:123 (the archive reference count drops to zero and `FUN_00418a50`
runs on the archive), the four-wrapper row at storm-file.md:281 ("run the
archive close `FUN_00418a50`, … then free the record … when flags bit 0 is
set") and the `FUN_00418e90` row at storm-file.md:284 ("lowers +0x148; at 0
closes it (`FUN_00418a50`) and frees it"). The oracle is
`tools/emu/sfile_archive_close.py`; the queue item that brought it here is
BK744. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x418a50 0x418b20 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00418a50` | `sfile_archive_close` | 208 bytes, plain `RET`, ECX the archive: the word at +0x150 nonzero skips the close and the frees and goes straight to the unlink; the handle at +0x10c goes to the `CloseHandle` import (slot `0x6cc134`) when it is not -1 and the word at +0x14c is 0; the blocks at +0x128, +0x138, +0x13c and +0x140, each when not 0, go through the Storm free `FUN_00412650` with `.\SOURCE\SFILE.CPP` and the lines 0x260, 0x261, 0x269 and 0x26a; then the archive leaves its list (successor at +0, predecessor at +4 negated outside the heap), a 0 successor leaving the record's two fields alone. `XrefsTo 0x418a50` on 2026-12-18 lists six call sites in five functions. `tools/emu/sfile_archive_close.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md). `d2d`
reads archives through StormLib, so there is nothing to diff (storm-file.md).
The name follows the siblings `sfile_handle_teardown` (`FUN_00419070`) and
`sfile_close` (`FUN_00419a80`, names.tsv).

## `FUN_00418a50` (`sfile_archive_close`)

208 bytes, `0x418a50..0x418b1f`, leading bytes `56 8b f1 85 f6 74 0d 83 be
50 01 00 00 00 …` (read from the PE image at the file offset of `0x418a50`,
2026-12-18):

```
00418a50  PUSH ESI
00418a51  MOV ESI,ECX                      ; the archive
00418a53  TEST ESI,ESI / JZ 0x418a64       ; a null archive only skips the +0x150 test
00418a57  CMP dword ptr [ESI+0x150],0
00418a5e  JNZ 0x418aef                     ; the skip word: on to the unlink
00418a64  MOV EAX,[ESI+0x10c]              ; the archive handle
00418a6a  CMP EAX,-1 / JZ 0x418a7f         ; -1: no handle of its own
00418a6f  CMP dword ptr [ESI+0x14c],0
00418a76  JNZ 0x418a7f                     ; the gate at +0x14c
00418a78  PUSH EAX
00418a79  CALL dword ptr [0x6cc134]        ; the CloseHandle import
00418a7f  MOV EAX,[ESI+0x128]
00418a85  TEST EAX,EAX / JZ 0x418a9b
00418a89  PUSH 0x0 / PUSH 0x260
00418a90  PUSH 0x6cf084 / PUSH EAX
00418a96  CALL 0x00412650                  ; the Storm free (ptr, file, line, flags), ret 0x10
00418a9b  MOV EAX,[ESI+0x138]              ; the same shape for +0x138,
00418ab7  MOV EAX,[ESI+0x13c]              ; +0x13c (line 0x269) and
00418ad3  MOV EAX,[ESI+0x140]              ; +0x140 (line 0x26a),
                                            ; lines 0x261, 0x269, 0x26a
00418aef  MOV EDX,[ESI]                    ; UNLINK: the node after
00418af1  TEST EDX,EDX / JZ 0x418b1e       ; a 0 successor: the two fields stay
00418af5  MOV ECX,[ESI+0x4]                ; the node before
00418af8  TEST ECX,ECX / JGE 0x418b00
00418afc  NOT ECX                          ; negative: the NOT of the stored word
00418afe  JMP 0x418b07                    ; and skip the bias arithmetic
00418b00  MOV EAX,ESI
00418b02  SUB EAX,[EDX+0x4]
00418b05  ADD ECX,EAX                      ; bias + archive - successor.bias
00418b07  MOV [ECX],EDX                    ; the slot takes the successor
00418b09  MOV EAX,[ESI]                    ; re-read after that store
00418b0b  MOV ECX,[ESI+0x4]
00418b0e  MOV [EAX+0x4],ECX                ; the successor takes the before word as stored
00418b11  MOV dword ptr [ESI],0x0
00418b17  MOV dword ptr [ESI+0x4],0x0
00418b1e  POP ESI
00418b1f  RET
```

A null record is not run and not modelled: the null gate at `0x418a53` only
skips the +0x150 test, and the next read `[0+0x10c]` at `0x418a64` faults,
the same shape `FUN_004192f0` shows with its null name pointer
(storm-file.md:101). The unlink idiom is the one storm-file.md:100 describes
for the record teardown: "the node keeps the successor at +0 and the
predecessor at +4, the predecessor stored negated outside the heap". The two
clears of the record's links sit behind the nonzero successor here, the gap
storm-file.md:100 states for the teardown ("a nonzero successor slot gates
the two clears of the record's links").

## Callers

`XrefsTo 0x418a50` on 2026-12-18 lists six call sites:

- `0x4190e7` in `sfile_handle_teardown` (`FUN_00419070`): the archive
  reference count at +0x148 drops and at zero the archive goes through
  `FUN_00418a50` and is freed with the tag `delete` and the line -1
  (names.tsv:123, storm-file.md:100);
- `0x419afe` and `0x419b5b` in `sfile_close` (`FUN_00419a80`): under the
  SFile lock, the record's archive reference drops and its handle closes
  (names.tsv:124);
- `0x418b26` in `FUN_00418b20`, one of the four wrappers storm-file.md:281
  groups ("ECX = record, stack flags (`ret 4`): run the archive close
  `FUN_00418a50`, file teardown `FUN_00419070`, stream destructor
  `FUN_004199a0` or request destructor `FUN_0041a020`, then free the record
  (tag `delete`) when flags bit 0 is set");
- `0x418ea0` in `FUN_00418e90`: "ECX = archive: lowers +0x148; at 0 closes
  it (`FUN_00418a50`) and frees it" (storm-file.md:284);
- `0x41b777` in `FUN_0041b6b0` (no names.tsv row yet).

## Reproducing

```
cd tools/emu && .venv/bin/python sfile_archive_close.py --exe /path/to/game.exe --mutation-check
```

40 cases and 31 planted defects, 12 of the cases fixed: the three-node shape
with a real handle and the four blocks set, the -1 handle, the gate at +0x14c
set, the skip word at +0x150 set, the record alone between the header and
itself with a -1 handle, the record whose successor slot is 0, the encoded
(negated) before word, a record with no blocks and a -1 handle, only the
first block, only the last block behind a set gate, skip word with a 0
successor and no blocks, and a gate word of `0x80000000` with only the first
block. The oracle runs game.exe's own code for the body with the Storm free
`FUN_00412650` and the `CloseHandle` import hooked as recorders; it claims the
ordered call log (the handle argument, the four pointers with their file,
line and flags words) and the dwords the call leaves in the record, its two
list neighbours and the watched words around them, including the two link
clears and the successor's before word.