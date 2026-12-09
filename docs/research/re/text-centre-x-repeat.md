# A second copy of the centring helper

`FUN_004953c0` sits at 0x4953c0, 78 bytes long: a fastcall with ECX a string id and EDX the x it is centred on, no stack
argument, returning `EDX - (text width >> 1)` in EAX. Oracle: `tools/emu/text_centre_x_repeat.py` (eight cases at four
combinations, three mutants caught).

```text
0x4953c3 SUB ESP,0xc8                      ; a 200-byte frame buffer at ebp-0xc8
0x4953cf XOR EAX,EAX / MOV ECX,0x32        ; zero the whole buffer with rep stosd
0x4953cb MOV ESI,EDX / MOV EDX,ECX         ; the two registers swap roles before any call
0x4953e0 CALL FUN_00524a30                 ; ECX the id -> a wide pointer in EAX
0x4953ed CALL FUN_005267e0                 ; wide_copy: ECX the buffer, EDX that pointer
0x4953f8 CALL FUN_00501820                 ; the copy's width (menu.md reads it as the width)
0x4953fd CDQ / SUB EAX,EDX                 ; a negative width gains 1 before the shift
0x495404 SAR ECX,1 / SUB EAX,ECX           ; EAX = EDX - width/2
```

`text_centre_x` (`FUN_0049aaa0`, names.tsv) runs the same sequence: fastcall (_, x), x less half the string's width. The
the two bodies match instruction by instruction; seven bytes differ, each of them a call displacement or the address-size prefix of
`rep stosd` (diff measured 2026-12-09 by walking both ranges with capstone). Unlike `text_centre_x`, which two callers
use (`FUN_0049aaf0`, `FUN_0049b330`), this copy has none.

## What belongs to it

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004953c0` | `text_centre_x_repeat` | Fastcall: ECX a string id, EDX the x. Zeroes a 200-byte frame buffer, resolves the id through `FUN_00524a30`, copies the text with `wide_copy`, measures it with `FUN_00501820` and returns `EDX - width/2`, the shift signed so a negative width rounds up first. The instruction sequence of `text_centre_x` (`FUN_0049aaa0`). XrefsTo: nothing (measured 2026-12-09) | no counterpart found in the tree for a centring helper of its own; d2d measures text through `scene.font.measure` (apps/d2d/ui.cpp) |

## The callees it reaches

- `FUN_00524a30`: resolves a string id to a wide pointer (indexed-message-copy.md, names.tsv rows for
  `popup_line_setup`, `char_select_count_line` and `keyconfig_key_label`).
- `wide_copy`, `FUN_005267e0`: ECX destination, EDX source; copies units up to and including the terminating NUL.
- `FUN_00501820`: tail-jumps into `FUN_005017d0` with the copy in ECX; menu.md reads its answer as a width.

## How it is reached

The disassembly of the whole binary holds no `call` to 0x4953c0 and a byte scan finds no absolute pointer to it
(2026-12-09). Two readings fit that: an unreferenced leftover the linker kept, or a duplicate written for a source file
that lost its caller. Nothing in the binary says which, so this item records the code and leaves the reason open.

## d2d

No counterpart found in the tree: d2d centres text with its own arithmetic at the call sites (apps/d2d/ui.cpp measures
each line through `scene.font.measure`, apps/d2d/session/touch.cpp halves a rectangle's width), and this duplicate has no
caller in game.exe to port from. The row exists to keep the address traced.

## Oracle notes

- The three callees are stubbed, which keeps the run independent of the MPQ string data: the resolver hands back a
  pointer to a fixed wide sample and the measurement answers a value each case sets. What is measured is the order of the
  three calls, what `wide_copy` receives and the halving.
- Widths are even and odd, and one is negative so the `cdq`/`sub eax,edx` before `sar ecx,1` shows up as an answer that
  differs by one from a plain shift.