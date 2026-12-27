# The 5-byte short/short packet — game.exe 1.14d

`FUN_004785d0` (`0x4785d0..0x4785f8`, 43 bytes, fastcall CL packet id, EDX first
word, one stack word, `RET 4`) builds a five-byte packet in its frame and hands
it to the packet queue `FUN_00478350` (collision.md:721, the queue that
deduplicates and sends C→S packets). The length travels in EDI and the buffer
on the stack:

```
004785d0  PUSH EBP
004785d1  MOV EBP,ESP
004785d3  SUB ESP,0x8
004785d6  MOV AX,word ptr [EBP + 0x8]      ; stack word, low 16 bits
004785da  PUSH EDI
004785db  MOV byte ptr [EBP - 8],CL        ; byte 0: packet id, low byte
004785de  LEA ECX,[EBP - 8]
004785e1  PUSH ECX
004785e2  MOV EDI,0x5                       ; length
004785e7  MOV word ptr [EBP - 7],DX         ; bytes 1..2: first word
004785eb  MOV word ptr [EBP - 5],AX         ; bytes 3..4: stack word
004785ef  CALL 0x00478350
004785f4  POP EDI
004785f5  MOV ESP,EBP
004785f7  POP EBP
004785f8  RET 0x4
```

Every argument is truncated to the width it is stored at: the packet id to a
byte, both values to words, little-endian. The two callers are
`FUN_004804e0` (`0x48071d`) and `FUN_00480b40` (`0x480b75`, the click
dispatch that picks this shape for every action that is not an attack, a
skill on a unit, or item interact).

## Oracle

`tools/emu/send_short_short.py` runs `FUN_004785d0` as game.exe wrote it and
hooks only `FUN_00478350` at its entry, recording EDI and the packet bytes
at its stack argument. Fixed cases cover zero, all-ones, a packet id above
`0xff` and word values above `0xffff`; random cases re-roll all three
arguments as full dwords. `--mutation-check` plants six defects in the model
(`length_wrong`, `id_as_word`, `first_as_dword`, `stack_as_dword`,
`words_swapped`, `id_from_edx`). Verified 2026-12-25: 200 cases at the
default count, and `--mutation-check` at the default count and at
`--count 1` on seeds 777 and 4242, each mutant caught. No MPQs are read.

`unitmode_click_send.py` and `position_correction.py` only hooked this
function; this oracle runs it.
