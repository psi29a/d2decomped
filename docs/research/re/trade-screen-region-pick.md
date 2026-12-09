# Trade-screen mouse position picked against three rectangles `FUN_004894d0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x4894d0..0x489576` with `objdump -d`, 2026-12-09.

```text
004894d3 CMP DWORD PTR [0x7bcbf0],0xb / JNE 0x489575   ; the trade-screen panel mode, else nothing
004894e0 MOV EDX,[EBP+8] / MOVZX EAX,WORD PTR [EDX+0xc]  ; x as an unsigned word
004894ed MOVZX ECX,WORD PTR [EDX+0xe]                  ; y the same way
004894f1 MOV [0x7bca4c],EAX / MOV [0x7bcbd8],ECX       ; both zero-extended into their globals
         (three rectangle tests follow, then either 0x489556 or 0x489560)
00489556 PUSH EDX / CALL FUN_004873a0                 ; hit: the record on
0048955c POP EBP / RET 0x4                            ; and straight out
00489560 CALL FUN_00487990                            ; miss step, unnamed
00489565 PUSH 0 / PUSH 0 / PUSH 0xffffffff            ; three dwords on the stack
0048956b OR EDX,0xffffffff / XOR ECX,ECX              ; ECX 0, EDX -1
00489570 CALL FUN_00502280
```

```sh
cd tools/emu
.venv/bin/python trade_screen_region_pick.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004894d0` | `trade_screen_region_pick` | One stack argument (ret 0x4), a message record, and only when `DAT_007bcbf0` equals 0xb: stores the record's words at `+0xc` and `+0xe` as unsigned into `DAT_007bca4c` / `DAT_007bcbd8`, then picks one of three rectangles by those coordinates. Inside any of them it calls `FUN_004873a0(record)`; otherwise it runs `FUN_00487990` and `FUN_00502280(ECX 0, EDX -1, stack -1, 0, 0)`. XrefsTo: 0 direct sites (measured 2026-12-09) | no counterpart found in the tree |

## The three rectangles and how their edges are treated

| Box | Bounds held at | x test | y test |
|---|---|---|---|
| A | `DAT_007bcaa0` / `..a4`, `..a8` / `..ac` | xmin <= x < xmax | ymin <= y <= ymax |
| B | `DAT_007ca34` / `..38`, `..3c` / `..40` | xmin < x < xmax | ymin <= y <= ymax |
| C | `DAT_007cb1c` / `..20`, `..24` / `..28` | xmin < x < xmax | ymin <= y <= ymax |

The difference between the boxes is only in the first bound: box A's x test accepts equality with `jl`
keeping it, while boxes B and C use `jle` to jump out on equality. The y tests match across the three boxes — `jl`
out on the lower bound, `jle` in on the upper one — except that box C's second y compare is `jg 0x489560`, so
a point above it falls through to the miss branch rather than reaching a shared exit.

Those two facts are why the oracle carries a case for each: a point sitting exactly on box A's right edge, one
exactly on box B's left edge and one exactly on box C's upper y bound. Reading them the other way round was my
first mistake here; the disassembly is strict on those edges, so they are outside.

## The panel mode and what it means

`DAT_007bcbf0` equal to 0xb is the trade screen: net-packets.md places that value in the trade packet
discussion (`0x78` trade with, `0x79` trade gold) and menu.md reads it for the trade screen's bars. On any
other panel mode nothing happens — no coordinate write and no call — which the oracle checks for modes 0,
`0xA`, `0xC` and `0xE`.

## The miss path

Two unnamed callees sit behind the miss branch. `FUN_00487990` shows up in frontier-ring.md as one of the steps
`npc_box_close` performs alongside `FUN_004b3c20` and `FUN_00455f20(0)`, and again in `cursor_item_gone`. The
second call is `FUN_00502280` with ECX 0 and EDX −1, the same wiring act1-end.md cites for it; the three
dwords pushed before it are `-1`, then 0, 0. The oracle hooks both rather than letting them run and records
the registers plus the three stack arguments, because a stand-in that popped two dwords instead of three leaves
the stray value where the function's `ret` picks up the return address — which is what happened on my first
run here, as a fault at EIP 0.

## Oracle

`tools/emu/trade_screen_region_pick.py` hooks the three callees and observes the trace, both coordinate globals
and whether a refused panel mode left them alone. The rectangle bounds are written per case from
`BOX_VALUES`, so each edge is a named number rather than a screen coordinate I would have to remember; the
record's two words are read through `movzx`, and one fixed case sets bit 15 in both of them to show the
zero-extension instead of a sign-extended load.

Fixed cases cover the three edges above plus their neighbours, points inside each box, a point outside each of
the three, and the four refused panel modes; random cases draw mode, x and y across the whole word range. Five mutants are
planted — box A's upper x edge inclusive, box B's lower x edge inclusive, box C's upper y edge strict, the two
coordinate globals swapped, and mode `0xC` accepted — each caught at `--count 1` as well as on the default run.