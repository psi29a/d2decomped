# The cursor hit test that derives two of its edges by arithmetic

`FUN_00494ff0` sits at 0x494ff0, 64 bytes long, and returns 1 or 0 in EAX. It takes the left edge and the bottom edge in
registers (EAX, EBX) plus two stack dwords (`ret 8`): a width added to the left one and a margin subtracted from the
bottom one. ECX carries no part of the test. Oracle: `tools/emu/cursor_in_offset_rect.py`, which also covers the second
copy at 0x4a8cf0 (see below; that sweep runs each case against both addresses).

```text
0x494ff5 MOV EDI,EAX                      ; the left edge
0x494ff7 CALL FUN_00468730 / MOV ESI,EAX  ; cursor x (DAT_0x7a6ab0)
0x494ffe CALL FUN_00468740                ; cursor y (DAT_0x7a6aac)
0x495003 CMP ESI,EDI    / JL out          ; cursor_x < left
0x495007 MOV ECX,[EBP+8] / ADD EDI,ECX    ; the right edge: left + width
0x49500c CMP ESI,EDI    / JG out          ; cursor_x > right
0x495010 MOV EDX,EBX    / SUB EDX,[EBP+0xc] ; the top edge: bottom - margin
0x495015 CMP EAX,EDX    / JL out          ; cursor_y < top
0x495019 CMP EAX,EBX    / JG out          ; cursor_y > bottom
0x49501e MOV EAX,1      -> RET 8
```

The four comparisons are signed and their edges inclusive. `cursor_in_rect` (`FUN_0048a790`, names.tsv) runs the same
four tests on values it is handed; here two of them come out of an add and a subtract, so a negative width puts the
right edge below the left one and a negative margin puts the top edge above the bottom one, each leaving no cursor
position able to pass. Both getters run before any comparison, whatever the four tests decide.

## What belongs to it

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00494ff0` | `cursor_in_offset_rect` | EAX left edge, EBX bottom edge in registers, two stack dwords (`ret 8`): a width and a margin. Reads the cursor through `FUN_00468730` / `FUN_00468740` and returns 1 only when `left <= x <= left + width` and `bottom - margin <= y <= bottom`, the four tests signed and inclusive; otherwise 0. ECX unused. XrefsTo: nothing (measured 2026-12-09) | no counterpart found in the tree |
| `FUN_004a8cf0` | `cursor_in_offset_rect_repeat` | The same body at a second address: EAX and EBX in registers plus two stack dwords (`ret 8`), the four signed inclusive tests on `left`, `left + width`, `bottom - margin` and `bottom`. XrefsTo found no reference to it, with no absolute pointer either (measured 2026-12-09) | no counterpart found in the tree |

## The callees it reaches

- `FUN_00468730` and `FUN_00468740`: one instruction each, returning `DAT_0x7a6ab0` and `DAT_0x7a6aac`, the cursor's x
  and y (names.tsv documents both through `cursor_refresh` and `cursor_in_rect`).

## How it is reached

The measurement says nothing reaches this code: the disassembly of the whole binary holds no `call` to 0x494ff0, and a
byte scan finds no absolute pointer to it anywhere in the image (2026-12-09). Its neighbours are unrelated -
`FUN_00494fc0`, 35 bytes before it, shuts UI `0x14` while `DAT_007bef00` is set. What the two stack dwords and EBX
would have been in real use is therefore unknown; the code's own arithmetic is what this doc records.

## d2d

No counterpart found in the tree: the cursor hit tests of menu.md and frontier-ring.md are written per panel with their
own constants, while `cursor_in_rect` covers the handed-values form. Porting this one would mean picking a caller
first, since 1.14d has none to copy from.

## The second copy at 0x4a8cf0

`FUN_004a8cf0` (`0x4a8cf0..0x4a8d2d`) runs the same fourteen instructions in the same order, with `push ebp / push esi
/ push edi` before them and `ret 8` on both exits. The third instance of this body sits at 0x44d320, which net-join.md:396
records as a mouse-in-box test taking EAX left, EBX bottom and two stack dwords; that copy is outside this queue and its
trace was not redone here. XrefsTo found no reference to 0x4a8cf0 (measured 2026-12-09).

## Oracle notes

- The sweep pairs four boxes with eight cursor points; each box puts an edge on a point, and two of them have a
  reversed window (a negative width, a negative margin) so the empty-window behaviour is measured rather than assumed.
- Cases are taken in point-major order so one run covers each box at one point; the mutants scan the whole sweep, which
  is what catches the exclusive-edge variants that only differ on an edge point.
- Both copies run the same sweep and share the seven mutants: `cursor_in_offset_rect.py` declares its two addresses on
  its `# gaps-runs:` line and loops over them for each case and each mutant, so a divergence between the copies would
  fail the run rather than be reported for only one of them.