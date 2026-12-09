# A click in the left half, upper band drives a panel and is handled `FUN_0048bd80`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x48bd80..0x48bde6` with `objdump -d`, 2026-12-09.

```text
0048bd83 MOV EAX,ds:0x71146c / CDQ / SUB EAX,EDX / SAR ESI,1   ; esi = the screen width halved
0048bd89 MOV EBX,ds:0x711470 / ADD EBX,0xffffffcf              ; ebx = the screen height minus 0x31
0048bd9b CALL cursor_x            ; FUN_00468730, returns edi
0048bda2 CALL cursor_y            ; FUN_00468740, returns eax; both run whatever the bounds answer
0048bda7..0048bdb5  0 <= x <= esi && 0 <= y <= ebx, else jump past everything
0048bdbe LEA ECX,[EDX+0x24] (37) / EDX 1 / PUSH 0 / CALL FUN_00455f20
0048bdc6 CALL FUN_0044da70        ; zeroes DAT_007a0650, 0654, 066c, 0670
0048bdcb MOV EAX,[EBP+8] / PUSH EAX
0048bdcf MOV DWORD PTR [EAX+0x18],0x1 ; handled
0048bdd6 MOV DWORD PTR [EAX+0x1c],0x0 ; result
0048bddd CALL FUN_00420290        ; marks the message handled and hands it on
```

One hundred and five bytes, one stack argument (ret 0x4), a window test and then three calls plus the two field
writes. The four registers hold: `DAT_0071146c` the screen width and `DAT_00711470` the screen height (cursor-units.md
names them max_x, char-panel.md gives x = width − 0x3c off the first), so the window is the left half of the screen
up to a y bound of height − 0x31 — the same figure chat-commands.md uses for its box's lower edge.

The cursor pair `FUN_00468730` / `FUN_00468740` is what names.tsv describes in `cursor_in_rect`, which reads them
from `DAT_0x7a6ab0` and `DAT_0x7a6aac`.

```sh
cd tools/emu
.venv/bin/python half_screen_click_handled.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0048bd80` | `half_screen_click_handled` | One stack argument (ret 0x4), a message record. Reads the cursor through `FUN_00468730` and `FUN_00468740`, then calls `FUN_00455f20(0x25, 1, 0)` and `FUN_0044da70()`, sets `+0x18` = 1 and `+0x1c` = 0 and calls `FUN_00420290(record)`, that trio of calls sitting behind `0 <= x <= DAT_0071146c / 2` and `0 <= y <= DAT_00711470 - 0x31`. Outside that window the two getters still run and nothing else does, neither field moving. XrefsTo: no direct call site (measured 2026-12-09) | no counterpart found in the tree |

## What belongs to it

UI id 0x25 is one `FUN_00455f20` drives: menu.md groups it with the left panels, and `notice_draw`
(`FUN_0048bc10`) tests `FUN_004538d0(0x25)` before drawing its art and text. The reset callee zeroes four words at
`DAT_007a0650`, `0x7a0654`, `0x7a066c` and `0x7a0670`; loading-screen.md lists it next to `FUN_0044da40`, and its
own body has a d2d oracle in tools/emu/d2common_inventory_ui.py.

The handler's shape matches the ones already traced in this range — mark handled, hand on — with the geometry in
front of it instead of a panel-mode global, so what decides the outcome here is the screen size and where the
cursor sits at the moment the message arrives.

## Oracle

`tools/emu/half_screen_click_handled.py` replaces the two cursor getters with stand-ins that return scripted x and
y, hooks `FUN_00455f20`, `FUN_0044da70` and `FUN_00420290`, and reads both record fields back. Sizes are chosen so
the halved width is odd, which is where a floor-versus-truncation difference in the division would show; the two
getters' results are asserted on the miss path too, since they run before the bounds are known.

Nine mutants are planted: the x bound made exclusive, the y bound made exclusive, the two bounds swapped, the left
bound made exclusive, and each of the three calls dropped together with the handled write, the result stored as 1
and the notify. Each is caught at `--count 1` as well as on the default run.