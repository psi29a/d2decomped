# The composite list walks `FUN_004F9870`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly of `0x4f9870..0x4f98dc` (109 bytes) with the Ghidra `Disasm`
script, 2026-12-22.  The persistent oracle is
`tools/emu/composite_list_walks.py`:

```sh
cd tools/emu && .venv/bin/python composite_list_walks.py --exe /path/to/game.exe --mutation-check
```

`FUN_004F9870` walks the composite list three times, once per draw pass.  It
takes no argument and ends in `POP ESI` / `RET`.  The list head is
`DAT_0087e838`, which `composite_list_head` (`FUN_00505150`) returns and
`composite_next` (`FUN_00505160`) steps through with the node's `+0xc4`;
src-frontier.md:139 and :140 name both helpers and record that this function is
their only caller.  Each pass re-reads the head, so a list that changes while it
is walked is walked again from the top by the next pass.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004F9870` | `composite_list_walks` | No argument, `POP ESI` / `RET`.  Three passes over the list at `DAT_0087e838`, each reading the head with `composite_list_head` and stepping with `composite_next` (the node's `+0xc4`) until it is null.  The first pass calls `composite_shadow_draw` (`FUN_00503A50`) per node, the second `FUN_00503BA0`, the third `composite_name_draw` (`FUN_00505810`) then `composite_hover_draw` (`FUN_00505A80`); ECX carries the node into each fastcall callee.  A null head skips its pass.  XrefsTo: 1 (2026-12-22) | no counterpart: d2d has no Battle.net chat screen to draw composites from |

## The disassembly

```text
004f9870  PUSH ESI
004f9871  CALL 0x00505150                ; composite_list_head
004f9876  MOV ESI,EAX
004f9878  TEST ESI,ESI
004f987a  JZ 0x004f9893                  ; an empty list skips the pass
004f9880  MOV ECX,ESI                    ; the loop top, ECX the composite
004f9882  CALL 0x00503a50                ; composite_shadow_draw
004f9887  PUSH ESI
004f9888  CALL 0x00505160                ; composite_next
004f988d  MOV ESI,EAX
004f988f  TEST ESI,ESI
004f9891  JNZ 0x004f9880
004f9893  CALL 0x00505150                ; the second pass
004f9898  MOV ESI,EAX
004f989a  TEST ESI,ESI
004f989c  JZ 0x004f98b6
004f98a0  MOV ECX,ESI
004f98a5  CALL 0x00503ba0                ; the item and emblem draw
004f98aa  PUSH ESI
004f98ab  CALL 0x00505160
004f98b0  MOV ESI,EAX
004f98b2  TEST ESI,ESI
004f98b4  JNZ 0x004f98a0
004f98b6  CALL 0x00505150                ; the third pass
004f98bb  MOV ESI,EAX
004f98bd  TEST ESI,ESI
004f98bf  JZ 0x004f98db
004f98c1  MOV ECX,ESI
004f98c3  CALL 0x00505810                ; composite_name_draw
004f98c8  MOV ECX,ESI
004f98ca  CALL 0x00505a80                ; composite_hover_draw
004f98cf  PUSH ESI
004f98d0  CALL 0x00505160
004f98d5  MOV ESI,EAX
004f98d7  TEST ESI,ESI
004f98d9  JNZ 0x004f98c1
004f98db  POP ESI
004f98dc  RET
```

The three draw callees each read the composite's `+0` flag word against a mask at
`0x6ce2xx` and draw or return accordingly: `composite_shadow_draw` wants bits 0
and 2 (src-frontier.md:126), `composite_name_draw` bit 1 and
`composite_hover_draw` bit 3 (:152, :153).  The second callee, `FUN_00503BA0`,
draws the item and emblem cel and advances the composite's frame counters; its
decompilation is in src-frontier.md's composite table.

## The caller

`XrefsTo 0x4f9870` on 2026-12-22 lists one call site: `FUN_004F98E0`
(`d2win_frame_draw`) at `0x4f9a0d`.  d2win-messages.md "The controls' draws"
places it there: the control callbacks whose `+8` has bit 3 clear run before it
and the ones with the bit set after, `DAT_007d55e8` then adds an alpha rectangle
over the whole buffer, and the cursor draw, `renderer_present` and the list free
close the frame.

## The oracle

`tools/emu/composite_list_walks.py` builds a chain of composite nodes in a fixed
heap block, writes its head into `DAT_0087e838`, hooks the four draw callees and
the two list helpers, and calls `FUN_004F9870`.  The model derives the ordered
hook log, the final registers and the chain image from the chain length alone.
Fixed cases cover an empty list, a single node, two nodes, one node short of the
region and the whole region; random cases re-roll the chain length.

`--mutation-check` plants twelve defects one at a time and requires each of them
to be caught: the second and third passes swapped, the shadow, items, hover or
name draw dropped, the name and hover draws split into two passes, the last node
skipped, one step short of the end, the head read twice or left unread, the
chain's first link cleared, the node stride taken as `0x80` and ESI left at the
last node.