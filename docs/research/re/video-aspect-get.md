# The getter for the word the video aspect code owns

`FUN_004f5180` (region 0x4f5180..0x4f5186) is two instructions: it returns `DAT_0x72da7c` in EAX and writes nothing.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x4f5180` | `video_aspect_get` | no argument, no frame: `mov eax,[ds:0x72da7c]` then `ret`. EAX is that word; nothing in the binary's initialised data or code writes it anywhere else. XrefsTo lists one call site (measured 2026-12-09) | `FUN_004f9cc0` at 0x4f9e00 | no counterpart located; d2d owns its own video state |

## The disassembly

```asm
004f5180  mov    eax,ds:0x72da7c   ; the word this function returns
004f5185  ret                      ; a bare return: no ebp, nothing to clean, ESP back at the caller's frame word
```

## Where it is called from

`FUN_004f9cc0`, which gaps.py places in `Src/Src/D2WinMain.cpp`, calls it and then tests the answer against zero:

```asm
004f9e00  call   FUN_004f5180
004f9e05  test   eax,eax
004f9e07  je     0x4f9f13            ; zero: the other path, reached with a pointer at [ebp-0x9c] too
```

So the word's being zero or not selects between two paths of that main-loop code. What it records beyond that was not
traced here: besides this getter the binary holds one instruction that touches `DAT_0x72da7c`, `video_aspect_free`
(`FUN_004f5280`, frontier-ring.md:237), which stores 0 for `-nofixaspect` or a `Fixed Aspect Ratio` registry value other
than 1. The name given here follows that documentation and states no more about the word than "the one that getter reads".

## d2d

No counterpart found in the tree; the ported video settings write their own state directly.

## Oracle notes

- `tools/emu/video_aspect_get.py` watches a span of nine dwords around the target: it installs a pattern with no zero
  dword in it, puts the case's word at the target, and gives the dword after it a distinct value when that matters. Cases
  cover zero, one, the pair around it, and words whose high halves are set.
- The observations are EAX against the case's own word, each dword of the span afterwards (a getter writes nothing),
  EBP restored to what the caller gave, and ESP where the bare `ret` leaves it. Four mutants cover a constant zero, only
  the low half of the word, the neighbour after it read instead of the target, and EDX returned in its place; the run
  catches those four on seeds 1, 5 and 9.

```sh
cd tools/emu
.venv/bin/python video_aspect_get.py --exe /path/to/game.exe --mutation-check
```