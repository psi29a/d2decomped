# In-game widgets: button, spinner, list box — game.exe 1.14d

The client's three other `UIWidget` classes beside the edit box
([ui-editbox.md](ui-editbox.md)), each an implementation and a wrapper
that owns one at `+8`. Names from RTTI (the locator at vtable − 4,
type descriptor +8):

| Class | Vtable | Locator | Slots | Built by |
|---|---|---|---|---|
| `ButtonImplementation` | `0x6da6f4` | `0x7001d4` | `+0x00` .. `+0x30` | `FUN_004baf20` (store.md "Stash gold") |
| `ButtonWrapper` | `0x6da72c` | `0x700220` | `+0x00` .. `+0x30` | `FUN_004bb0f0` (vtable stored at `0x4bb125`) |
| `SpinnerImplementation` | `0x6da83c` | `0x700304` | `+0x00` .. `+0x30` | `FUN_004bc340` |
| `SpinnerWrapper` | `0x6da874` | `0x700350` | `+0x00` .. `+0x30` | `FUN_004bc480` (`spinner_ctor`) |
| `ListBoxWrapper` | `0x6daaa4` | `0x70039c` | `+0x00` .. `+0x3c` | `FUN_004bf8f0` (vtable stored at `0x4bf928`) |
| `ListBoxImplementation` | `0x6daaec` | `0x7003e8` | `+0x00` .. `+0x3c` | `FUN_004bf650` (npc-menu.md "The list box") |

The first twelve slots are `UIWidget`'s (`0x6da6c0`, every slot the
pure-call stub): `+0x00` the deleting destructor, `+0x04` the draw,
`+0x08` the wheel, `+0x0c` a press, `+0x10` a release, `+0x14` a mouse
move, `+0x18` a character, then `+0x1c` .. `+0x2c`. The slots are
`__thiscall`; "ret 4" is one stack argument (the message), "0" a slot
that returns 0. The NPC dialog walks its widgets through these slots
(npc-menu.md "The dialog's handlers"). Read from the disassembly
(capstone over game.exe) and the vtables' bytes; no oracle was run.

## Button

Fields (constructor `FUN_004baf20(x, y, row, callback)`, `ret 0x10`):
`+0x08` x, `+0x0c` y (the bottom), `+0x18` height and `+0x1c` width (the
cel's, `FUN_006018f0` / `FUN_006018c0`), `+0x20` held, `+0x24` Enter
takes it (0 from the constructor), `+0x28` the callback, `+0x2c` cleared
by the constructor and by a release off the button (no slot here reads
it), `+0x30` the u16 frame from the 4-byte row at `0x7275a8` + row × 4
and `+0x32` the row (its string is the row's second u16, `0x7275aa`).

On the button means x ≤ mouse x ≤ x + width and y − height ≤ mouse y ≤ y,
edges in (the event's u16 x `+0xc`, y `+0xe`).

| Slot | `ButtonImplementation` | `ButtonWrapper` |
|---|---|---|
| `+0x00` | `FUN_004bafd0`: its vtable back, `FUN_004be080`, then with bit 0 of the argument `FUN_00412650(this, "delete", -1, 0)` | `FUN_004bae30`: `FUN_004badd0`, then the same delete |
| `+0x04` | `FUN_004bb000`: the draw (store.md) | `FUN_004baea0` |
| `+0x08` | `FUN_004badc0`: 0 | `FUN_004bae60` |
| `+0x0c` | `FUN_004bac70`: on the button, held = 1, Sounds.txt row 4 (cursor_button_click, `FUN_004b9a00` ECX 4), 1; else 0 | `FUN_004bae70` |
| `+0x10` | `FUN_004bacd0`: 0 when not held. On the button, held = 0 and the callback's result (ECX = the button); off it, `+0x2c` and held = 0, 0 | `FUN_004bae80` |
| `+0x14` | `FUN_004bad70`: 0 | `FUN_004bae90` |
| `+0x18` | `FUN_004bad40`: with `+0x24` set, a character 0xd (the event's `+8`) that isn't a repeat (bit 30 of `+0xc`) calls the callback and returns its result; else 0 | `FUN_004baeb0` |
| `+0x1c` | `FUN_004bad80`: 0 | `FUN_004baed0` |
| `+0x20` | `FUN_004bad90`: 0 | `FUN_004baec0` |
| `+0x24` | `FUN_004bada0`: 0 | `FUN_004baee0` |
| `+0x28` | `FUN_004badb0`: 0 | `FUN_004baef0` |
| `+0x2c` | `FUN_004bac50`: 0 (plain `ret`) | `FUN_004baf00` |
| `+0x30` | `FUN_004bac60`: `+0x24` = the argument | `FUN_004baf10` |

Each wrapper slot from `+0x04` loads `[this+8]`, its vtable and the same
slot, and jumps. `FUN_004badd0` (the wrapper's destructor, only caller
`0x4bae36`): its vtable back; when `+8` is set, that object's slot
`+0x00` with 1; then `FUN_004be080` (`UIWidget`'s vtable back).

## Spinner

Fields (`FUN_004bc340(x, y, across, callback)`, `ret 0x10`): `+0x08`
x, `+0x0c` y, `+0x24` height and `+0x28` width (the cel
`%s\ui\menu\spinner`, `FUN_004788b0`, kept at `+0x50`), `+0x2c` across.
The first arrow sits at (x + 1, y) (`+0x10`, `+0x14`); the second beside
it at (x + width, y) when across is set, else below it at (x + 1, y +
height + 1) (`+0x18`, `+0x1c`). `+0x20` a wheel step waiting, `+0x30` a
press taken, `+0x34` / `+0x38` the first / second arrow held, `+0x3c`
the callback, `+0x40` draws while held, `+0x44` the press's tick,
`+0x48` the last step's tick, `+0x4c` set while the press calls the
callback.

On the first arrow: x1 < mouse x < x1 + width, y1 − height < mouse y ≤
y1. On the second: x2 < mouse x < x2 + width, y2 − height < mouse y < y2.

| Slot | `SpinnerImplementation` | `SpinnerWrapper` |
|---|---|---|
| `+0x00` | `FUN_004bc450`: `FUN_004bbe10` (its vtable back, the cel freed by `FUN_00478a00`, `FUN_004be080`), then the delete | `FUN_004bc250`: `FUN_004bc1f0` (as `FUN_004badd0`), then the delete |
| `+0x04` | `FUN_004bbe70`: the draw (store.md); arrow frames 2 × first held and 2 × second held + 1 | `FUN_004bc2c0` |
| `+0x08` | `FUN_004bc050`: the wheel (the event's s16 `+0xa`, `RET 4`): up holds the first arrow (`+0x34` = 1, `+0x38` = 0), down the second (`+0x34` = 0, `+0x38` = 1), and sets `+0x20` = 1 (0 leaves all three untouched); either way the message is taken (`+0x18` = 1, `+0x1c` = 0, `FUN_00420290`), 1 (`tools/emu/ui_wheel_flags.py --mutation-check`) | `FUN_004bc280` |
| `+0x0c` | `FUN_004bc0a0`: the press (store.md) | `FUN_004bc290` |
| `+0x10` | `FUN_004bc160`: after a press (`+0x30`), `+0x40` and `+0x30` = 0, and a held arrow (the first before the second) is let go for 1; else 0 | `FUN_004bc2a0` |
| `+0x14` .. `+0x28` | `FUN_004bc1a0`, `FUN_004bc190`, `FUN_004bc1b0`, `FUN_004bc1c0`, `FUN_004bc1d0`, `FUN_004bc1e0`: 0 | `FUN_004bc2b0`, `FUN_004bc2d0`, `FUN_004bc2f0`, `FUN_004bc2e0`, `FUN_004bc300`, `FUN_004bc310` |
| `+0x2c` | `FUN_004bbf90`: the direction, 1 while the first arrow is held, else 2 while the second is, else 0 (plain `ret`) | `FUN_004bc320` |
| `+0x30` | `FUN_004bbfb0`: the step (store.md); a waiting wheel step lets both arrows go, clears `+0x20` and is 1 | `FUN_004bc330`: calls the implementation's `+0x30`, then `ret 4` |

The wheel needs no press: the draw that follows sees an arrow held and
calls the callback, and the step slot answers 1 once and lets the arrow
go. `FUN_004bc330` is
the only wrapper slot that calls rather than jumps; it takes a stack
argument the implementation's slot doesn't.

## List box

npc-menu.md "The list box" holds the fields and the slots the hire
window reaches. The rest:

| Slot | `ListBoxImplementation` | `ListBoxWrapper` |
|---|---|---|
| `+0x00` | `FUN_004bf8c0`: `UIWidget`'s vtable, then the delete (the rows are inside the object) | `FUN_004bed10`: `FUN_004becc0` (its vtable back, `+8`'s slot `+0x00` with 1, then `UIWidget`'s vtable stored inline), then the delete |
| `+0x04` | `FUN_004bee90` (draw) | `FUN_004bedd0` |
| `+0x08` | `FUN_004be860` (wheel) | `FUN_004bee20` |
| `+0x0c` | `FUN_004bf430` (press) | `FUN_004bed80` |
| `+0x10` | `FUN_004bf530` (release) | `FUN_004bed90` |
| `+0x14` | `FUN_004beb70` (move) | `FUN_004beda0` |
| `+0x18` | `FUN_004bebc0` (Enter) | `FUN_004bedb0` |
| `+0x1c` | `FUN_004be910` (step up) | `FUN_004bed50` |
| `+0x20` | `FUN_004be990` (step down) | `FUN_004bed40` |
| `+0x24` | `FUN_004bea40`: 0 | `FUN_004bed60` |
| `+0x28` | `FUN_004bea30`: 0 | `FUN_004bed70` |
| `+0x2c` | `FUN_004bec30`: the selected row `+0x180738` (plain `ret`) | `FUN_004bedc0` |
| `+0x30` | `FUN_004be110` (the thumb) | `FUN_004bede0` → `+0x3c` |
| `+0x34` | `FUN_004be0a0`: the row count, u16 `+0x180748` | `FUN_004bedf0` → `FUN_004bec40` |
| `+0x38` | `FUN_004be0b0`: empties the list: each row's six lines get a 0 first character (rows `0x300e` apart from `+0x8`, lines `0x800`), and the count 0 | `FUN_004bee00` → `+0x34` |
| `+0x3c` | `FUN_004be500` (add) | `FUN_004bee10` → `+0x38` |

A wrapper slot with no arrow calls the implementation's same slot. So
the wrapper never reaches the thumb (the draw calls it), and its `+0x34`
jumps straight to `FUN_004bec40`, which is in no vtable: the value
(`+0x300a`) of row n when 0 ≤ n < the count and n < 0x80; otherwise the
internal error, line 0x46c (0x80 or more rows), 0x46d (n not below the
count) or 0x46e (n negative).

## Not reached

No call, jump or pointer to these (byte scan of `0x401000` .. `0x7d0000`
for the address, and of `.text` for an E8 / E9 to it). Each is the hit
test its class's slots make inline:

- `FUN_004bac00`: on the button (the test above), `ret 4`.
- `FUN_004bbef0`, `FUN_004bbf40`: on the spinner's first, second arrow.
- `FUN_004be810`: inside the list box, x < mouse x < x + width and y <
  mouse y < y + height (`+0x180708` .. `+0x180714`), edges out.

Beside them, `FUN_004b15f0` (between the monster helpers and the NPC
code) has none either: a u16 below 0x100 goes through the table at
`0x730778` (ASCII capitals to small letters, and the cp1252 small
letters `0x9a`, `0x9c`, `0xe0` .. `0xfe` but `0xf7`, and `0xff` to their
capitals), any other unchanged, into the stack argument's u16.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00453ee0` | the panels' shared button and spinner objects destroyed as one shuts | its store, stash and trade buttons are values its panels draw and test themselves |
| `FUN_004b7970`, `FUN_004b7c00`, `FUN_004b7c60`, `FUN_004b8580`, `FUN_004b85e0`, `FUN_004bb530`, `FUN_004bb560`, `FUN_004bb5b0`, `FUN_004bb5e0`, `FUN_004bb600`, `FUN_004bb9b0`, `FUN_004bb9d0`, `FUN_004bbbb0`, `FUN_004be8d0` | widget constructor: position, cel, size and callback into the object | its widgets are values its panels draw and test themselves (rules/ui/hire_list.hpp, session/update.cpp gold box): no widget classes or vtables |
| `FUN_004bb170`, `FUN_004bb9f0`, `FUN_004bba50`, `FUN_004bbd50` | widget destructor / deleting destructor / base vtable store | its widgets are values its panels draw and test themselves (rules/ui/hire_list.hpp, session/update.cpp gold box): no widget classes or vtables |
| `FUN_004bb200`, `FUN_004bb5d0`, `FUN_004bb5f0`, `FUN_004bb950`, `FUN_004bb960`, `FUN_004bb970`, `FUN_004bb990`, `FUN_004bb9a0` | widget vtable slot that only returns 0 or stores its argument in a field | its widgets are values its panels draw and test themselves (rules/ui/hire_list.hpp, session/update.cpp gold box): no widget classes or vtables |
| `FUN_004bba80`, `FUN_004bba90`, `FUN_004bbaa0`, `FUN_004bbab0`, `FUN_004bbac0`, `FUN_004bbad0`, `FUN_004bbae0`, `FUN_004bbaf0`, `FUN_004bbb00`, `FUN_004bbb10`, `FUN_004bbb20`, `FUN_004bbb30`, `FUN_004bbb50`, `FUN_004bbb60`, `FUN_004bbb80`, `FUN_004bbb90`, `FUN_004bbba0` | virtual thunk: tail-calls the same slot of the implementation at +8 (Button / EditBox / Spinner / ListBox wrappers) | its widgets are values its panels draw and test themselves (rules/ui/hire_list.hpp, session/update.cpp gold box): no widget classes or vtables |
