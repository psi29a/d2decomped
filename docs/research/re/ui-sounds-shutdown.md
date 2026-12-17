# SOURCE: UI-sounds shutdown — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited` on 2026-12-17
(`python3 tools/gaps.py`): `00515070` (160 bytes) — net-join.md:1032 lists it
in the tail of the front-end screen, right after the `Sleep(0)` loop that
waits on `ui_sounds_busy`; src-frontier.md:210 lists it among the callers of
`sample_stop` (`FUN_00515ee0`); ui_sounds_busy.md:29 puts it after the same
wait loop; and tools/emu/ui_sounds_busy.py:24 cites it as the shutdown of the
state that oracle walks. The queue item that brought it here is BK733. It is
the counterpart of `ui_sounds_init` (`FUN_00514db0`, names.tsv), which raises
the flag, creates the section at `0x8817c4` (the `InitializeCriticalSection`
import slot `0x6cc210`, called at `0x514dc8`) and fills the eight sample
slots. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x515070 0x515110 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00515070` | `ui_sounds_shutdown` | 160 bytes, plain `RET`, no arguments. Gates on the UI-sounds flag `DAT_008817fc`: clear, a plain `RET` with the globals and the registers untouched. Set, two passes over the eight sample slots at `0x8817dc` (the loop bound is the immediate `0x8817fc`, the flag word itself): the first calls `sample_stop` (`FUN_00515ee0`) on each slot, the second calls the sample free (`FUN_005160d0`) on each and zeroes the slot after the call. Then it drains the WAV-record chain headed at `DAT_00881800`: per node it reads the data pointer at `+0x50` and the next link at `+0x5c` before freeing, frees the data with `SMemFree` (`FUN_0040b3c0`, tag `.\Src\D2SoundFast.cpp` at `0x6dead4`, line `0x62`, flags 0) when the data pointer is set, frees the node itself with line `0x63`, and re-heads the chain from the link read ahead. The flag word goes to 0 and the section at `0x8817c4` goes through `DeleteCriticalSection` (import slot `0x6cc1fc`), whose callee pops the pushed word. `XrefsTo 0x515070` on 2026-12-17 lists two call sites: `0x435c7e` in `d2d_frontend_screen_run` (`FUN_004359d0`, names.tsv) and `0x442012` in `FUN_00441b70`. `tools/emu/ui_sounds_shutdown.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md).

## `FUN_00515070` (`ui_sounds_shutdown`)

160 bytes, `0x515070..0x51510f`, `83 3d fc 17 88 00 00 0f 84 92 00 00 00 56
be dc 17 88 00 8b 0e e8 56 0e 00 00 83 c6 04 81 fe fc 17 88 00 7c ee be dc
17 88 00 8d 9b 00 00 00 00 8b 0e e8 29 10 00 00 c7 06 00 00 00 00 …`
(`DumpBytes 0x515070 0x515110 0x10 /tmp/bk733-b.txt`):

```
00515070  CMP dword ptr [0x008817fc],0x0 ; the UI-sounds flag: clear returns at once, flag and slots untouched
00515077  JZ 0x0051510f
0051507d  PUSH ESI                       ; ESI is the slot/chain walker, restored on the way out
0051507e  MOV ESI,0x8817dc               ; ESI = the eight sample slots
00515083  MOV ECX,dword ptr [ESI]        ; ECX = the slot's sample
00515085  CALL 0x00515ee0                ; sample_stop (names.tsv, src-frontier.md:210)
0051508a  ADD ESI,0x4
0051508d  CMP ESI,0x8817fc               ; loop bound: the flag word's address, an immediate
00515093  JL 0x00515083                  ; eight slots
00515095  MOV ESI,0x8817dc               ; second pass over the same slots
0051509a  LEA EBX,[EBX]                  ; no-op: EBX passes through
005150a0  MOV ECX,dword ptr [ESI]
005150a2  CALL 0x005160d0                ; the sample free (unnamed in names.tsv): sample_release, unlink, tagged free
005150a7  MOV dword ptr [ESI],0x0        ; the slot is zeroed after the call
005150ad  ADD ESI,0x4
005150b0  CMP ESI,0x8817fc
005150b6  JL 0x005150a0
005150b8  MOV EAX,[0x00881800]           ; EAX = the WAV-record chain head
005150bd  TEST EAX,EAX
005150bf  JZ 0x005150f9                  ; empty chain: skip to the section delete
005150c1  MOV ECX,dword ptr [EAX + 0x50] ; the node's data pointer
005150c4  TEST ECX,ECX
005150c6  MOV ESI,dword ptr [EAX + 0x5c] ; the next link, read before either free
005150c9  JZ 0x005150de                  ; no data: free the node alone
005150cb  PUSH 0x0                       ; flags
005150cd  PUSH 0x62                      ; line 0x62
005150cf  MOV EDX,0x6dead4               ; .\Src\D2SoundFast.cpp
005150d4  CALL 0x0040b3c0                ; SMemFree(data, tag, 0x62, 0)
005150d9  MOV EAX,[0x00881800]           ; the head, re-read after the data free
005150de  PUSH 0x0                       ; flags
005150e0  PUSH 0x63                      ; line 0x63
005150e2  MOV EDX,0x6dead4
005150e7  MOV ECX,EAX                    ; ECX = the node
005150e9  CALL 0x0040b3c0                ; SMemFree(node, tag, 0x63, 0)
005150ee  TEST ESI,ESI
005150f0  MOV EAX,ESI                    ; the link read ahead becomes the head
005150f2  MOV [0x00881800],EAX
005150f7  JNZ 0x005150c1                 ; walk on while a link remains
005150f9  PUSH 0x8817c4                  ; the section ui_sounds_init created
005150fe  MOV dword ptr [0x008817fc],0x0 ; the flag goes to 0
00515108  CALL dword ptr [0x006cc1fc]    ; DeleteCriticalSection (IAT, pefile), callee pops the word
0051510e  POP ESI
0051510f  RET
```

The stack balances with the callee popping its word: `PUSH ESI` at entry, one
`PUSH 0x8817c4` before the import call, `POP ESI` after it, plain `RET` —
the stdcall shape `DeleteCriticalSection` has, which the pefile name for the
import slot at `0x6cc1fc` confirms.

## Helpers

- `sample_stop` (`FUN_00515ee0`, names.tsv): under the lock it closes an open
  stream and stops the buffer; here it runs on each slot before the free pass.
- The sample free (`FUN_005160d0`, no names.tsv row): releases the sample
  (`sample_release`, `FUN_00516070`), unlinks it from the sample list and
  frees it with the `.\Src\D2SoundSmp.cpp` tag; `sample_release` is the row
  src-frontier.md ties to it.
- `SMemFree` (`FUN_0040b3c0`): the tagged free, mpq-archives.md:45 and
  gdi-driver.md:180 name it. Four inputs: ECX the pointer, EDX the file
  string, and two stack words, the line and the flags (pushed flags first,
  then line).
- `DeleteCriticalSection`: the IAT entry at `0x6cc1fc`; the import names from
  pefile on `deps/bin/game.exe` (2026-12-17) are `InitializeCriticalSection`
  at `0x6cc210`, `LeaveCriticalSection` at `0x6cc214`,
  `EnterCriticalSection` at `0x6cc218`, `Sleep` at `0x6cc258` and
  `GetTickCount` at `0x6cc260` — the slots the neighbouring UI-sounds code
  uses.

## Globals

- `0x8817dc..0x8817fb`: the eight sample slots, filled by `ui_sounds_init`
  and zeroed here after each free.
- `0x8817fc`: the UI-sounds flag. `ui_sounds_busy` (`FUN_00514fb0`,
  names.tsv) reads it, `ui_sounds_init` sets it, and the two loop bounds at
  `0x51508d` and `0x5150b0` compare against its address as an immediate —
  eight slots of four bytes from `0x8817dc` end exactly there.
- `0x881800`: the WAV-record chain head. `ui_sound_play` (`FUN_00514ec0`,
  names.tsv) prepends its records: `+0x50` the data, `+0x54` the size,
  `+0x58` the stereo flag and `+0x5c` the next link. The drain here reads
  the link at `+0x5c` before freeing the node, so the chain keeps walking
  even when the free pool reuses the node's memory.
- `0x8817c4`: the critical section `ui_sounds_init` creates at `0x514dc8`;
  the section word itself is passed to `DeleteCriticalSection` here.

## Registers at the `RET`

On the early path (flag clear) EAX, ECX and EDX come back as they went in and
the globals stay untouched. With the flag set: EAX is the
`DeleteCriticalSection` answer; ECX is the incoming ECX until the free pass
leaves the last slot's value, and while the chain drains it is the node
pointer of the last `SMemFree` — so a non-empty chain returns the last freed
node, an empty one the stale slot-7 word. EDX is `0x6dead4` from the first
chain free on, and the incoming EDX when the chain is empty (the stop and
free passes leave it as it came). EBX passes through (`LEA EBX,[EBX]` is a
no-op), ESI is saved and restored, EBP is untouched, and ESP lands back on
the entry value. After the run the eight slots, the chain head and the flag
are 0.

## The callers

`XrefsTo 0x515070` on 2026-12-17 lists two sites. `00435c7e -> 00515070`
inside `d2d_frontend_screen_run` (`FUN_004359d0`, names.tsv): the tail
net-join.md:1032 reads runs `FUN_00515020`, a `Sleep(0)` loop while
`ui_sounds_busy` answers non-zero (`0x435c63` and `0x435c75`,
ui_sounds_busy.md:29), then this call. `00442012 -> 00515070` inside
`FUN_00441b70`: the site follows a `GetTickCount` call through slot
`0x6cc260` at `0x44200c`; net-join.md's table lists `FUN_00441b70` as the
screen body `d2win_screen_run` (`FUN_00442150`) calls.

## Reproducing

```
cd tools/emu && .venv/bin/python ui_sounds_shutdown.py --exe /path/to/game.exe --mutation-check
```

40 cases and 30 planted defects, 9 of the cases fixed: the early path with
the flag clear, the flag set with the slots and the chain clear, the happy
path with eight set slots and three chain nodes, a node whose data pointer
is 0, an alternating slot pattern with a first data-less node, set slots
with an empty chain (the stale slot-7 ECX), a five-node chain with
alternating data pointers, a mixed slot and single-node case, and the early
path with everything clear but the sentinels. The oracle hooks `sample_stop`,
the sample free and `SMemFree` as recorders — each logs its address, the ECX
and EDX at the call and the stack words — replaces the `DeleteCriticalSection`
import slot with its own recorder, and runs game.exe's own code for the body,
with the slots, the nodes and the data in scratch heap. Runs on 2026-12-17:
the default count answers `ok: 40 cases` with 30 mutants caught, and
`--count 1` answers `ok: 9 cases` with the 30 mutants caught.