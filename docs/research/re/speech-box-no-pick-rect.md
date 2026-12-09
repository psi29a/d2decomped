# Around the NPC speech box, drop the latched unit and install a no-pick rectangle

`FUN_0049e810` (0x49e810..0x49e85a, 74 bytes) takes no argument and returns with a plain `ret`. It assembles one
four-dword rectangle from three globals, installs it as the area the unit picker skips, and drops whatever the cursor
currently had latched.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x49e810` | `speech_box_no_pick_rect` | No arguments, plain `ret`. Builds `{DAT_0x7bf278 - 0xa, DAT_0x7225fc, DAT_0x7bf278 + 0x14f, min(DAT_0x7225fc + 0xb6, DAT_0x711470 - 0x35)}` on its own frame and calls `FUN_00467430` with its address, then `FUN_00466fe0()`; the first stores those four dwords at `DAT_0x7a6a7c..+0xc` and sets `DAT_0x7a6a9c` = 1, the second zeroes `DAT_0x7a6a94` / `DAT_0x7a6a98`. XrefsTo: no direct call site and one pointer scan found none (measured 2026-12-09) | no counterpart located; d2d has `speech.npc` state (`apps/d2d/session.hpp:592`) and no picker-exclusion rectangle |

## The disassembly

```asm
0049e816  mov    eax,ds:0x7225fc                   ; the box's top (npc-talk.md: 12)
0049e81b  mov    ecx,ds:0x711470                   ; the screen height
0049e821  mov    [ebp-0xc],eax                     ; rect[1] = top, stored before the add
0049e824  add    eax,0xb6                          ; a candidate bottom
0049e829  add    ecx,0xffffffcb                    ; height - 0x35, its cap
0049e82c  cmp    eax,ecx / jl keep                 ; unsigned: the wrap keeps whichever side is smaller
0049e833  mov    [ebp-0x4],ecx                     ; rect[3] = bottom
0049e836  mov    eax,ds:0x7bf278                   ; the box's x
0049e83b  lea    ecx,[eax-0xa] / mov [ebp-0x10],ecx ; rect[0] = left
0049e841  add    eax,0x14f
0049e846  lea    ecx,[ebp-0x10]                    ; the rectangle's address
0049e849  mov    [ebp-0x8],eax                     ; rect[2] = right
0049e84c  call   FUN_00467430                      ; ECX that address
0049e851  call   FUN_00466fe0
```

## What belongs to it

- `FUN_00467430` (0x467430) is the rectangle setter: with a non-null ECX it copies `[ecx]`, `[ecx+4]`, `[ecx+8]` and
  `[ecx+0xc]` to `DAT_0x7a6a7c`, `+0x80`, `+0x84` and `+0x88`, then sets `DAT_0x7a6a9c` = 1; with null it clears that
  flag. cursor-units.md:286 records what the pair is for — `FUN_00467130` leaves such a rectangle out of the unit pick
  while `DAT_0x7a6a9c` is set.
- `FUN_00466fe0` (0x466fe0) is three instructions clearing `DAT_0x7a6a94` and `DAT_0x7a6a98`, which cursor-units.md:3-4
  names as the unit latched under the cursor. collision.md:976 already cites it as that clear.
- The two source globals are this box's own geometry. npc-talk.md gives the speech box `x = (W - 0x145)/2` and `top = 12`,
  and game_all.c sets `DAT_0x7bf278 = (DAT_0x71146c - 0x145) / 2`, so `DAT_0x7bf278` is that x and `DAT_0x7225fc` its
  top. The rectangle therefore reaches 0xa left and 0x14f right of a box 0x145 wide, and 0xb6 down from its top with the
  screen height capping it at H - 0x35 — the same `H - 0x31`-style margin cursor-units.md:286 uses for the pick.

## How it is reached

Neither a direct call nor an absolute pointer to 0x49e810 exists in the image (full-image `call` scan and a little-endian
byte scan, both measured 2026-12-09), so this one stays unattributed on the caller side; `tools/gaps.py` files it in
`UI/text.cpp`, the file npc-talk.md gives for that box's builder. The rectangle is read by the picker rather than by a
caller of this function, which is why nothing here can name an owner: the effect lands in globals the pick reads on its
next pass.

## Oracle notes

`tools/emu/speech_box_no_pick_rect.py` runs `FUN_0049e810` with both helpers left as game.exe's own code, since each is a
handful of moves; it preloads the two latch words with a known value so a missing clear shows up. The assertions read
`DAT_0x7a6a7c..+0xc`, `DAT_0x7a6a9c` and the latch pair back after the call.

```sh
cd tools/emu
.venv/bin/python speech_box_no_pick_rect.py --exe /path/to/game.exe --mutation-check
```