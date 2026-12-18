# SOURCE: glide bink frame — game.exe 1.14d

Row `0050fd10` (221 bytes) of `build/gaps/functions.tsv` carried status
`cited` on 2026-12-18 (`python3 tools/gaps.py`): module `SRC`, file column
`SRC/?`, one caller, three callees, one ported caller. The cite is
video.md:34, the heading "## Playback (`FUN_0050fdf0`, one frame
`FUN_0050fd10`)"; the queue item that brought it here is BK747, which
lists Src/glBlocks.cpp (game-srcfiles.tsv:405-406 maps the nearby
`0050f870`/`0050f8c0` there). The oracle is
`tools/emu/glide_bink_frame.py`. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x50fd10 0x50fdf5 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050fd10` | `glide_bink_frame` | 221 bytes, no arguments: one Bink frame onto the Glide framebuffer while the window flag `DAT_007c9140` is set (zero: the epilogue at `0x50fde9`, EAX untouched); `_BinkDoFrame` on the film handle `DAT_00880c0c`; a null critical section `DAT_007c9134` the abort trio with code 0x39; `EnterCriticalSection`, `grLfbLock(1, 0, 5, 0, 0, &local)` with the local `{0x14, 0, 0, 0, 0}`; on success `_BinkCopyToBuffer(handle, local+4, local+8, [handle+4], DAT_00880c08, DAT_00880c04, DAT_00880c14)` then `grLfbUnlock(1, 0)`, `LeaveCriticalSection`; the tail: handle +0xc equal to +8 sets the done flag `DAT_00880c18` = 1 and returns the handle, else `_BinkNextFrame(handle)` and its result. `XrefsTo 0x50fd10` on 2026-12-18 lists one call site, `FUN_0050fdf0` at 0x50ffc0. `tools/emu/glide_bink_frame.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md). d2d plays
its Bink cinematics through ffmpeg (apps/d2d/frontend/video.hpp:10, which
cites game.exe's loop `FUN_0050fdf0`), so the Glide Bink path has no d2d
counterpart to diff. The sibling `FUN_006bbbf0` (video-drivers.md:641, the
Direct3D cutscene driver's "One Bink frame") has the same shape over a
second set of globals and a fatal 0x3d in place of the 0x39 here.

## `FUN_0050fd10` (`glide_bink_frame`)

221 bytes per the gaps row, `0x50fd10..0x50fdec`; the disassembly ends at
the `RET` of `0x50fdec` and the caller starts at `0x50fdf0`. Head bytes
`55 8b ec 83 ec 14 83 3d 40 91 7c 00 00 0f 84 c6 00 00 00 a1 0c 0c 88 00
50 ff 15 c4 c5 6c 00` (read from the PE image at the file offset of
`0x50fd10`, 2026-12-18):

```
0050fd16  CMP dword [0x7c9140],0 / JZ 0x50fde9  ; the window flag: epilogue,
          ; EAX untouched — the oracle harness zeroes EAX at entry
0050fd23  MOV EAX,[0x880c0c] / PUSH EAX / CALL [0x6cc5c4]  ; _BinkDoFrame(handle)
0050fd2f  MOV EAX,[0x7c9134] / TEST EAX,EAX / JNZ 0x50fd54
0050fd38  PUSH 0x39 / CALL 0x408090 / PUSH EAX / PUSH 0x6cc837
0050fd45  CALL 0x408a60 / ADD ESP,0xc / PUSH -1 / CALL 0x681e09  ; fatal 0x39
0050fd54  PUSH EAX / CALL [0x6cc218]   ; EnterCriticalSection(DAT_007c9134)
0050fd5b..0050fd78 ; the local at EBP-0x14: {0x14, 0, 0, 0, 0}
0050fd7b  CALL [0x87eadc]              ; grLfbLock(1, 0, 5, 0, 0, &local)
0050fd81  TEST EAX,EAX / JZ 0x50fdbb   ; lock failure: no copy, no unlock
0050fd85..0050fdab ; _BinkCopyToBuffer(handle, local+4, local+8, [handle+4],
          ; DAT_00880c08, DAT_00880c04, DAT_00880c14) via [0x6cc5c0]
0050fdb5  CALL [0x87ead8]              ; grLfbUnlock(1, 0)
0050fdbb  MOV EAX,[0x7c9134] / PUSH EAX / CALL [0x6cc214]  ; LeaveCriticalSection
0050fdc7  MOV EAX,[0x880c0c] / CMP [EAX+0xc],[EAX+8] / JNZ 0x50fde2
0050fdd4  MOV [0x880c18],1 ; epilogue / RET  ; last frame: done flag, EAX = handle
0050fde2  PUSH EAX / CALL [0x6cc5bc]   ; _BinkNextFrame(handle), its result in EAX
0050fde9  MOV ESP,EBP / POP EBP / RET  ; the flag-zero target lands here
```

The copy pushes the two lock words by value: `0x50fda1` and `0x50fda5`
load the contents of `[EBP-0x10]`/`[EBP-0xc]`, the surface pointer and the
stride `grLfbLock` writes into local +4/+8 of the local at `[EBP-0x14]` — the same two words
`FUN_00509210` reads from its own info record (video-drivers.md:336, "the
lock's stride"), and the slots themselves are listed at video-drivers.md:304
(`0x87ead8` `grLfbUnlock`, `0x87eadc` `grLfbLock`). The flag `DAT_007c9140`
is the window-open flag `FUN_00509bc0` stores from its callers' ECX (the
`grSstWinOpen` first argument) at 0x509c64, `FUN_00509aa0` clears on close
(video-drivers.md:346), and the D3D cutscene driver clears as well
(video-drivers.md:517); video.md:34 and the sibling at video-drivers.md:641
gate on it too. The fatal path runs the usual trio: the code 0x39 pushed at
`0x50fd38`, `FUN_00408090` (which hands back its call site `0x50fd3f`),
`FUN_00408a60` with `DAT_006cc837` (the empty string; runtime-support.md
"The internal-error path"), then `FUN_00681e09(-1)`. The code therefore
rides the address log entry; the exit itself takes -1.

## Callers

`XrefsTo 0x50fd10` on 2026-12-18 lists one call site: `FUN_0050fdf0` at
0x50ffc0 (no names.tsv row; the video.md:34 heading calls it the playback
loop). That loop opens the film (`_BinkOpen` with mode-dependent flags into
`DAT_00880c0c`), zeroes the done flag `DAT_00880c18` (0x50fe07), sets the
copy flag `DAT_00880c14` = 2 (0x50fe26), and centres the picture from
`DAT_007c9138`/`DAT_007c913c` against the handle's width and height; each
pass, when `_BinkWait` answers 0 and the film runs on, it calls this
function at 0x50ffc0. video.md:34 describes the loop; deviations.md:77
(approximation 17, "Cinematic timing") records d2d's wall-clock pacing as
the port's choice.

## Reproducing

```
cd tools/emu && .venv/bin/python glide_bink_frame.py --exe /path/to/game.exe --mutation-check
```

40 cases and 25 planted defects, 12 of the cases fixed: the window flag
zero, the null critical section, the lock succeeding mid-film and on the
last frame, the lock failing mid-film and on the last frame, distinct copy
arguments, a second critical section, a distinct next-frame result, the
copy flag zero, distinct handle geometry, and a mid-film alternate
configuration. The oracle plants the globals and a fake Bink handle record
(width, height, frame, frame count) at fixed addresses, hooks the five
binkw32/KERNEL32 imports and the two glide3x slots as recorders, runs the
abort trio as hooks, and claims the ordered call log, the EAX (the handle
or the next-frame result) or the fatal code, and the done flag
`DAT_00880c18`. The watched words — the flag, the section, the handle, the
two offsets, the copy flag — must keep their planted values, and the handle
record must come back untouched.
