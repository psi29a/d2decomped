# The cube screen picks its mouse position against two rectangles `FUN_0048a0f0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x48a0f0..0x48a185` with `objdump -d`, 2026-12-09.

```text
0048a0f3 CMP DWORD PTR ds:0x7bcbf0,0xe           ; menu.md: the cube panel's own mode, set by FUN_0048a460
0048a0fa JNE  0x48a184                           ; any other mode: straight to the epilogue
0048a100 MOV EDX,[EBP+8]                         ; the record
0048a103 MOVZX EAX,WORD PTR [EDX+0xc]            ; x
0048a10d MOVZX ECX,WORD PTR [EDX+0xe]            ; y
0048a111 MOV ds:0x7bca4c,EAX / MOV ds:0x7bcbd8,ECX   ; written whatever the tests answer
0048a11c..0048a134  box A: x >= DAT_007bcaa0 && x < DAT_007bcaa4 && y >= DAT_007bcaa8 && y <= DAT_007bcaac
0048a136..0048a154  box B: x >= DAT_007bcb74 && x < DAT_007bcb78 && y >= DAT_007bcb7c && y <= DAT_007bcb80
   hit -> 0048a17e PUSH EDX / CALL FUN_004873a0  ; char-panel.md: walks the box table at 0x7bcc58
   miss -> xor eax,eax; push eax; push eax; push -1; or edx,-1; xor ecx,ecx
           DAT_007bcbe4/bbe8/bf4/bf8 = 0
           CALL FUN_00502280                     ; the hover-text routine
```

One hundred and fifty-two bytes, one stack argument (ret 0x4). Both rectangles are strict on the upper x bound
and inclusive on the upper y bound — `jl`/`jge` against the lower pair and `jle` against the upper y — which is
the edge pattern trade-screen-region-pick.md records for its first rectangle. The four bounds live in globals
rather than in the text, so a test has to write them itself.

```sh
cd tools/emu
.venv/bin/python cube_screen_region_pick.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0048a0f0` | `cube_screen_region_pick` | One stack argument (ret 0x4), a message record. When `DAT_007bcbf0` equals `0xe` it reads the words at `+0xc` and `+0xe` as x and y, stores them in `DAT_007bca4c` and `DAT_007bcbd8`, then picks one of two rectangles; a hit calls `FUN_004873a0(record)`, a miss clears `DAT_007bcbe4`, `DAT_007bcbe8`, `DAT_007bcbf4` and `DAT_007bcbf8` and calls `FUN_00502280(ECX 0, EDX -1, -1, 0, 0)`. XrefsTo: no direct call site (measured 2026-12-09) | no counterpart found in the tree |

## What belongs to it

`DAT_007bcbf0` = 0xe is the cube's own mode: menu.md ties it to `FUN_0048a460`, the S->C 0x77 action that opens
the Horadric Cube panel and loads `PANEL\supertransmogrifier`. The two coordinates are stored to the same globals
trade-screen-region-pick writes before its own tests, so a reader of `DAT_007bca4c` sees whichever panel handled
the message last.

The miss path is where this handler differs from that one. It clears the four hovered-item globals itself — the
words stash-screen-hover-clear.md also clears — and then calls `FUN_00502280`, which char-panel.md documents as
the hover-text routine (`FUN_00502280(text, x, y, centred)`, emptied by `FUN_00456ee0` at the frame start). The
trade-screen handler calls `FUN_00487990` there instead and leaves those four globals alone.

## Oracle

`tools/emu/cube_screen_region_pick.py` hooks `FUN_004873a0` with its one argument and `FUN_00502280`, recording
EDX, ECX and the three stack dwords of the hover-text call, then reads back the two coordinate words and the four
hovered globals. The rectangle bounds are written into their globals before each call (100..200 by 300..400 for
box A, 500..600 by 700..800 for box B), so a case can sit exactly on an edge: x = 100 and y = 300 are in, x = 99
and x = 200 are out, y = 400 is in and y = 401 out.

Eight mutants are planted — a gate widened to also accept 0xf, each of the four edge rules flipped on one box,
the box-table call dropped on a hit, the hover-text call dropped on a miss, and the hovered globals left untouched
on a miss. Each is caught at `--count 1` as well as on the default run.