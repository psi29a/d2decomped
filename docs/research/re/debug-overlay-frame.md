# The frames-per-second and debug overlay `FUN_00477980`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x477980..0x477bb9` with Ghidra headless, 2026-12-15. The function takes no stack word and no
register argument. Its one caller is the world draw `FUN_0044c990`, which reaches it at `0x44cb22`;
net-join.md lists `FUN_0044c990` as entry 0 of the table at `0x70ef0c`, the step the client's frame
runs to draw.

The body does two things. It keeps a one-second window over the frame count, and while the overlay is
on it draws ten debug lines.

## The counter block

| Address | Held here | What it is |
|---|---|---|
| `0x7bb390` | the published rate | the frames of the window that just closed |
| `0x7bb394` | the window's start | the tick the open window started at |
| `0x7bb398` | frames | the frames counted in the open window |
| `0x7bb39c` | skips | the frames counted since the overlay opened |
| `0x7bb3a0` | opened at | the tick the overlay opened at, 0 while it is closed |

`0x7bb3a4` is the switch: `/framerate` flips it and clears `0x7bb3ac`, `/fps` sets `0x7bb3ac`
(chat-commands.md). `0x7bb3a4` is read at `0x47798c` into EDX and tested twice, once for the window
opening and once at `0x4779e7` to decide whether the lines are drawn. `0x7bb3ac` gates the five
memory lines at `0x477b0e`.

```text
00477986  CALL dword ptr [0x006cc260]    ; GetTickCount -> EAX
0047798c  MOV EDX,dword ptr [0x007bb3a4]
00477994  SUB ECX,dword ptr [0x007bb394] ; ms since the window started
0047799a  TEST EDX,EDX
0047799c  JZ 0x004779b6
0047799e  CMP dword ptr [0x007bb3a0],0x0
004779a5  JNZ 0x004779b6
004779a7  MOV [0x007bb3a0],EAX           ; the overlay opens at this tick
004779ac  MOV dword ptr [0x007bb39c],0x0 ; and its skip count drops
004779b6  CMP ECX,0x3e8
004779bc  JA 0x004779ce
004779be  ADD dword ptr [0x007bb398],0x1
004779c5  ADD dword ptr [0x007bb39c],0x1
004779cc  JMP 0x004779e7
004779ce  MOV [0x007bb394],EAX           ; a new window starts here
004779d3  MOV EAX,[0x007bb398]
004779d8  MOV [0x007bb390],EAX           ; published
004779dd  MOV dword ptr [0x007bb398],0x0
004779e7  TEST EDX,EDX
004779e9  JNZ 0x004779f5
004779eb  MOV dword ptr [0x007bb3a0],EDX ; the switch is off: the window closes
004779f1  MOV ESP,EBP
004779f3  POP EBP
004779f4  RET
```

The window test is unsigned: a wrap does not itself close the window; for start `0xfffffff0` and
tick `0x10`, the unsigned difference is `0x20`, so the window stays open. The counter block runs with the switch off too, so the frames and the skips keep
counting while nothing is drawn; only the opening (which needs the switch) and the closing are
skipped. On the rollover arm EAX holds the frames just published, and on the other arm it still holds
the tick, which is what the function returns when the switch is off.

## The lines

Each line goes through `FUN_004f6890` (renderer_debug_text, video-drivers.md's `+0xc8` slot), which
hands the driver's own entry the x, the y, the format and the block of words the format converts. The
table is in call order.

| Call | x | y | Format | Words |
|---|---|---|---|---|
| `0x477a0b` | `0xa` | `0x2` | `0x6d721c` `"%d FPS  %d Skip"` | `0x7bb390`, `FUN_0044daf0` |
| `0x477a25` | `0xa0` | `0x2` | `0x6d7210` `"Ping: %d"` | `FUN_0044ce60` |
| `0x477a5d` | `0xa` | `0x10` | `0x6d7204` `"Phys:%d/%dm"` | the block's `+8` less `+0xc`, then `+8` |
| `0x477a84` | `0xa0` | `0x10` | `0x6d71f8` `"Page:%d/%dm"` | the block's `+0x10` less `+0x14`, then `+0x10` |
| `0x477b06` | `0x1f4` | `0x2` | `0x6d71b0` `"Video: %s"` | the buffer at `[EBP-0x20]` |
| `0x477b2a` | `0xa` | `0x78` | `0x6d71a0` `"GFX Memory->%i"` | `FUN_0046f980` |
| `0x477b4a` | `0xa` | `0x84` | `0x6d7188` `"COF Memory->%i of %i"` | `FUN_0046f990`, `FUN_0046f9a0` |
| `0x477b6a` | `0xa` | `0x90` | `0x6d7168` `"Sprite Cache Memory->%i of %i"` | `FUN_005fee10`, `FUN_005fee40` |
| `0x477b84` | `0xa` | `0x9c` | `0x6d7158` `"Async Files->%i"` | `FUN_0040abe0` |
| `0x477ba4` | `0xa` | `0xa8` | `0x6d7138` `"CelData Cache Memory->%i of %i"` | `FUN_005fee60`, `FUN_005fee70` |

The last five sit behind `0x477b0e`, so `/fps` (which sets `0x7bb3ac`) holds them off while the first
five stay. The two-word lines push the second word first, so the format's first `%i` reads the getter
called second: `FUN_0046f990` after `FUN_0046f9a0`, `FUN_005fee10` after `FUN_005fee40` and
`FUN_005fee60` after `FUN_005fee70`.

`FUN_0044daf0` returns `DAT_007a04b0`, the counter net-join.md follows, and `FUN_0044ce60` returns
`DAT_007a04a4`. `FUN_0040abe0` is `XOR EAX,EAX; RET` (runtime-support.md).

The two memory lines read a `MEMORYSTATUS` block the caller presets to `0x20` bytes at `[EBP-0x40]`
and fills through `[0x6cc1f4]` (GlobalMemoryStatus):

```text
00477a31  MOV dword ptr [EBP + -0x40],0x20
00477a38  CALL dword ptr [0x006cc1f4]
00477a3e  MOV EAX,dword ptr [EBP + -0x38] ; dwTotalPhys
00477a43  SUB EAX,dword ptr [EBP + -0x34] ; less dwAvailPhys
00477a46  SHR ECX,0x14
00477a49  ADD ECX,0x1
00477a4c  PUSH ECX
00477a4d  SHR EAX,0x14
00477a50  ADD EAX,0x1
00477a53  PUSH EAX
```

Both words are shifted by 20 and raised by one, so a zero byte count still prints 1.

## The mode word

`FUN_004f5140` (renderer_mode) answers `DAT_007c8cb0`, and the answer minus one indexes the table at
`0x477bbc`:

```text
00477a8c  CALL 0x004f5140
00477a91  ADD EAX,-0x1
00477a94  CMP EAX,0x6
00477a97  JA 0x00477ae5                  ; 0x6cc780 "Unknown"
00477a99  JMP dword ptr [EAX*0x4 + 0x477bbc]
```

| Slot | Mode | Word |
|---|---|---|
| `0x477bbc` | 1 | `0x6d71ec` "Software" |
| `0x477bc0` | 2 | `0x6d71ec` "Software" |
| `0x477bc4` | 3 | `0x6d71e0` "DirectDraw" |
| `0x477bc8` | 4 | `0x6d71d8` "Glide" |
| `0x477bcc` | 5 | `0x6d71d0` "OpenGL" |
| `0x477bd0` | 6 | `0x6d71c4` "Direct3D" |
| `0x477bd4` | 7 | `0x6d71bc` "RAVE" |

Mode 1, 3, 4 and 6 are the four tables video-drivers.md lists, and modes 2, 5 and 7 are the names that
doc calls empty. Mode 0 and any mode above 7 fall through to "Unknown" at `0x6cc780`. The chosen word
goes through the CRT's `sprintf` (`0x6823fd`) into the 0x20-byte buffer at `[EBP-0x20]`, which the
`"Video: %s"` line then reads; the seven words and "Unknown" hold no conversion spec, so the text the
buffer gets is the word itself.

The tail ends with the one-byte stub `FUN_00481850` (debug-overlay-noop.md) at `0x477bac` and then
`FUN_00477760` at `0x477bb1`, and the epilogue is `MOV ESP,EBP; POP EBP; RET`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00477980` | `debug_overlay_frame` | The frame's overlay call: a one-second window over the frame count published through `0x7bb390`, the skip count `0x7bb39c` reset when the overlay opens (the opening tick at `0x7bb3a0`) and `0x7bb3a0` itself cleared to 0 when `/framerate`'s switch at `0x7bb3a4` goes off, then ten debug lines through `FUN_004f6890` — the rate, the ping, two `MEMORYSTATUS` lines, the video mode's word and the five memory lines `/fps` can hold off. Caller `FUN_0044c990` (`0x44cb22`); 1 site measured 2026-12-15 | not ported |

## Oracle

`tools/emu/debug_overlay_frame.py` runs the function with each callee hooked, so the run records what
it asks for and the model written from the disassembly repeats it: the tick, the eleven value getters
in call order, `GlobalMemoryStatus`, the ten lines with the words each format converts, the `sprintf`
of the mode word, the stub and the closing call. The five counter globals come back as they were left,
with EAX, EBX, EBP, the ESP a plain `RET` leaves and EIP on the harness marker.

The cases cover the window on both sides of `0x3e8` ms and across a wrapped tick, the window opening
and closing, the switch off, the tail flag set and the mode table's seven words plus the two arms that
reach "Unknown". The `debug_overlay_frame.py --exe /path/to/game.exe --mutation-check` run (2026-12-15)
plants one defect at a time in the model — the window test, the counter resets, the line order, the
two memory words, the mode indexing and the tail gate among them — and prints one `caught` line per
mutant at the default count and at `--count 1`.

```sh
cd tools/emu
.venv/bin/python debug_overlay_frame.py --exe /path/to/game.exe --mutation-check
```