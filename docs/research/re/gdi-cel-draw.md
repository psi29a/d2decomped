# GDI cel draw

`FUN_006c84b0` (`0x6c84b0..0x6c8595`, 232 bytes) is the GDI driver's cel
draw: the body of slot `+0x84` of the renderer table at `0x74c4a8` (the word
at `0x74c52c`), and the call behind `FUN_006c8910` (`gdi_cel_draw_forward`,
GDI slot `+0x80`), which forwards four of its five driver arguments.

    stdcall, ret 0x10
    ECX  the cel
    EDX  x
    [ebp+0x8]  y          (a0)
    [ebp+0xc]  frame byte (a1)
    [ebp+0x10] kind       (a2)
    [ebp+0x14] tail word  (a3)

The cels.md "The anchor" note pairs this function with `FUN_006c85a0` and the
DirectDraw pair `FUN_00511fb0` / `FUN_005120a0` as the two renderer tables'
cel draws.

## The reading

1. `FUN_006001f0(cel, 0, 1)` loads the cel's data (video-drivers.md:364 gives
   the same call for `FUN_0050a260`). A zero answer returns 0.
2. `ESI = [cel + 0x3c]`, the cel header. The four getters of `src-cel-box-overlap.md`
   read it: `FUN_006018c0` width (`+0x04`) into `[ebp-0x4]`, `FUN_006018f0`
   height (`+0x08`) into `[ebp-0x8]`, `FUN_00601920` offset_x (`+0x0c`),
   `FUN_00601950` offset_y (`+0x10`).
3. Four signed tests cull the cel, each one returning 0:

       offset_x + x                < [0x7c9138]    buffer width
       width + offset_x + x      >= 0
       offset_y + y              >= 0
       offset_y + y - height      < [0x7c913c]    buffer height

   The offset_y getter runs only once both x tests pass, so a cel culled
   horizontally leaves it unread.
4. `FUN_006c8250(kind, &frame)` copies the dword at `[kind*4 + 0x74c5a0]` over
   the caller's frame word and answers a blend value. The caller took the old
   frame's low byte into ESI before the call.
5. The blend starts at 0. A low byte of 0xff picks no entry; otherwise the
   byte's `>> 3` picks `[[0x7c9150] + 0xc + index*4]` from the palette table.
   Kind 7 then takes `[[0x7c9150] + 0x118]`, whatever the byte was.
6. `FUN_006014c0` places the cel with eleven stack words, in the order the
   pushes build them: the cel, x, y, `DAT_0098a168`, `DAT_0098a16c`, the
   buffer base `DAT_007c9154`, the buffer height `[0x7c913c]`, the buffer
   width `[0x7c9138]`, the blend, the helper's answer, and the tail word.
   The tenth word is the value `FUN_006c8250` returned — EAX still holds it at
   the `PUSH EAX` at `0x6c8565`. The function then returns 1.

The two origin words are the GDI path's leaves; cels.md:51 lists them among the
untraced globals.

## The DirectDraw twin

`FUN_00511fb0` is 232 bytes as well and carries status `ported` in
functions.tsv. Comparing the two 232-byte bodies byte for byte leaves 25
differing bytes. Decoding each `E8` call site:

| Site | GDI | DirectDraw |
|---|---|---|
| 1 | `FUN_006001f0` | `FUN_006001f0` |
| 2..5 | `FUN_006018c0`, `FUN_006018f0`, `FUN_00601920`, `FUN_00601950` | the same four |
| 6 | `FUN_006c8250` | `FUN_00511d70` |
| 7 | `FUN_006014c0` | `FUN_006014c0` |

Six sites resolve to the same address; the blend helper differs. The other two
differing dwords are the origin operands: GDI reads `DAT_0098a168` and
`DAT_0098a16c`, DirectDraw `DAT_0088129c` and `DAT_008812a0` — the mode words
`FUN_00511df0` (`ddraw_mode_width_set`) writes, per frontier-ring.md:276.

## The oracle

`tools/emu/gdi_cel_draw.py` hooks the cel read, the four getters, the blend
helper and the draw, logging each call with its arguments. It plants the cel,
the header word, a blend table of 80 entries, the buffer width and height, the
buffer base and the two origin words, then runs the function under Unicorn and
compares the returned 0 or 1 with the whole call log. The 23 planted defects
cover the cel-read gate, the getter order, the four cull tests, the blend
index and the kind 7 entry, and each of the eleven blit words.

    cd tools/emu && .venv/bin/python gdi_cel_draw.py --exe /path/to/game.exe --mutation-check

No counterpart in d2d: the GDI renderer path is not ported (cels.md "The
anchor").