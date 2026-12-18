# The GDI rectangle in a draw mode `FUN_006c8a60`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x6c8a60..0x6c8bf5`, 405 bytes, 2026-12-18. `XrefsTo 0x6c8a60` on that date lists one call site,
`0x6c8c3a -> 006c8a60 [UNCONDITIONAL_CALL] in FUN_006c8c00` (`cel_dispatch`, names.tsv), and one data
reference, `0074c560 -> 006c8a60 [DATA]`: the word of the renderer table that `gdi-cel-draw.md:5`
bases at `0x74c4a8`, which makes this the slot `+0xb8`. video-drivers.md:213 describes that slot as "A
rectangle in a draw mode (the dark strips, the lightning flash)" with the DirectDraw twin `FUN_00512710`,
and video-drivers.md:554 records the same slot of another driver as "the rectangle (ECX, EDX, then x1,
y1, colour, mode) clamped to the screen, nothing when flat, fatal (0x2b) when inverted". This page
re-reads the body, ties the mode table to its addresses and ties the routine to its oracle.

```text
006c8a73  CALL FUN_006c8250 (ECX = mode, EDX = &[ebp-8])   ; EAX the blend table, [ebp-8] the kind
006c8a78  ECX = [0x7c9138] - 1                            ; the buffer width less one
006c8a8e  x0 = min(max(ECX, 0), width - 1)                ; SETLE / SUB / AND, then CMP / JL
006c8aa7  x1 = min(max([ebp+8], 0), width - 1)
006c8aaf  x0 == x1 -> return x0                           ; the flat column
006c8ab5  ESI = [0x7c913c] - 1                            ; the buffer height less one
006c8ae5  y0 == y1 -> return x0                           ; the flat row
006c8aed  y1 > y0 -> 0x6c8b0b, else the fatal arm
006c8af1    PUSH 0x32 / CALL FUN_00408090                 ; answers 0x6c8af6, its own caller
006c8afc    PUSH EAX / PUSH DAT_006cc837 / CALL FUN_00408a60
006c8b06    PUSH -1 / CALL FUN_00681e09                   ; exit(-1)
006c8b0b  ESI = [0x7c9154] + y0 * [0x7c9138] + x0         ; dest
006c8b1a  EDI = y1 - y0 (rows) / EDX = [ebp-8] (kind)
006c8b24  kind == 1 -> 0x6c8bb5 / kind == 2 -> 0x6c8b65 / else the fill at 0x6c8b40
006c8b40    per row: CALL FUN_00681ef0 (dest, colour & 0xff, x1 - x0), dest += width
006c8bd0    kind 1: per pixel  p[i] = table[p[i]]
006c8b84    kind 2: per pixel  p[i] = table[(p[i] << 8) | (colour & 0xff)]
006c8bef  POP EDI / POP ESI / POP EBX / MOV ESP, EBP / POP EBP / RET 0x10
```

The frame is `PUSH EBP; SUB ESP, 8; PUSH EBX/ESI/EDI`, so `[ebp-4]` holds the blend table the
dispatch answered and `[ebp-8]` its kind. ECX and EDX carry the near corner, the four stack words the
far corner, the colour and the mode, and `RET 0x10` drops them.

## The clamps and the two flat arms

Each coordinate goes through `SETLE` / `SUB` / `AND`, which is `max(v, 0)`, then a `CMP` against the
screen size less one that keeps the smaller of the two. The x edges are clamped against `[0x7c9138]`
and the y edges against `[0x7c913c]` — the draw-buffer width and height that `gdi_set_pixel`
(`FUN_006c8c50`) and `gdi_clear_buffer` (`FUN_006c9220`) use — and the base is `[0x7c9154]`. The flat
column test runs before the y edges are read, so a flat column answers even when the rows are
inverted; the flat row test runs before the inversion test. Both arms answer the clamped x0 in EAX
and leave the buffer untouched.

The x edges carry no inversion test. A span with `x1 < x0` reaches the pixel loops with a negative
column count and would iterate 2^32 times, so the oracle keeps its cases on the `x1 >= x0` side and
this page records the gap rather than a behaviour.

## The mode dispatch

`FUN_006c8250` (`0x6c8250..0x6c82a9`) is shared with `gdi_cel_draw` (gdi-cel-draw.md step 4). It
copies the dword at `[mode*4 + 0x74c5a0]` into the caller's kind word, then jumps through the table
at `0x6c82ac` when the mode is 6 or below; above that it answers 0. Measured at those two addresses
2026-12-18:

| mode | kind | table pointer |
|---|---|---|
| 0 | 2 | `[[0x7c9150] + 0x8]` |
| 1 | 2 | `[[0x7c9150] + 0x4]` |
| 2 | 2 | `[[0x7c9150]]` |
| 3 | 1 | `[[0x7c9150] + 0x104]` |
| 4 | 1 | `[[0x7c9150] + 0x108]` |
| 5 | 0 | 0 |
| 6 | 1 | `[[0x7c9150] + 0x10c]` |
| above 6 | the word read at that index | 0 |

The words past mode 6 of the kind table are index 7:`0`, 8:`0xffffff`, 9:`0`, 10:`0`, 11:`0`,
12:`0x1010101`, 13:`1`, 14:`0`, and 0 through index 16; the dispatch answers table 0 for each of
them, so mode 13 pairs kind 1 with a null pointer and would translate through address 0. `cel_dispatch` only produces modes 0..5, and
those are the modes the GDI driver reaches through this slot.

## The three bodies

Kind 2 walks the rows from `dest` by `[0x7c9138]` and, per pixel, shifts the old byte left by eight,
adds the colour byte stored over `[ebp+8]` and reads the 64k table; the colour word is re-read from
`[ebp+0x10]` at the head of each row and masked to a byte by the `MOVZX`. EAX at the return is
`(last old pixel << 8) | table byte`, because `MOV AL` leaves the index's high byte in place.

Kind 1 does the same walk with the 256-entry table indexed by the pixel byte alone, and answers the
table pointer, which `[ebp-4]` holds from `0x6c8bbd`.

The other kinds fill: `FUN_00681ef0` (`memset`, three stack words, `nstack 0` with the caller's
`ADD ESP, 0xc`) takes the row pointer, the colour byte and the column count, and answers the row
pointer, so EAX is the last row's `dest`. Its zero-length and zero-fill paths answer the same
pointer, and the wide-store shortcut at `0x68a797` stays out of reach while `[0x994c88]` is 0, which
is what the image holds.

The column count is `x1 - x0` and the row count `y1 - y0`; the `rows == 0` guards at `0x6c8b31`,
`0x6c8b67` and `0x6c8bb7` sit behind the inversion test and cannot be reached.

## What belongs to it

`cel_dispatch` (`FUN_006c8c00`, GDI slot `+0xbc`) is the caller and the reason the mode argument
exists: it classifies the low byte of its own mode word — `0xc0` and up to 5, `0x80` and up to 2,
`0x40` and up to 1, `1..0x3f` to 0, and 0 makes no call — pushes `code, a2, a1, a0` and returns this
routine's EAX unchanged, with ECX and EDX inherited. loading-screen.md:148 describes the DirectDraw
side of the same pair: `FUN_005128b0` turns the alpha byte into a draw mode and `FUN_00512710` draws
the rectangle through the PL2 alpha table of that mode, clamping both far edges to the screen size
less one. The GDI pair here is `FUN_006c8c00` and this routine.

## Oracle

```sh
cd tools/emu
.venv/bin/python gdi_rect_mode_draw.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006c8a60` | `gdi_rect_mode_draw` | stdcall `ret 0x10`: ECX x0, EDX y0, `[ebp+8]` x1, `[ebp+0xc]` y1, `[ebp+0x10]` colour, `[ebp+0x14]` mode. `FUN_006c8250` turns the mode into a kind and a blend table, both x edges are clamped to `[0, [0x7c9138]-1]` and a flat column answers x0, then both y edges to `[0, [0x7c913c]-1]` and a flat row answers x0; `y1 < y0` takes the fatal arm (`DAT_006cc837`, the caller address `FUN_00408090` answers, then exit -1) and the pushed line `0x32` stays unread. Otherwise `dest = [0x7c9154] + y0 * width + x0` and kind 2 writes `table[(old << 8) \| colour]` per pixel over the 64k table, kind 1 writes `table[old]` over the 256-entry table, and any other kind calls `FUN_00681ef0(dest, colour, x1 - x0)` per row. EAX is x0 on the flat arms, the table pointer for kind 1, `(last old << 8) \| table byte` for kind 2 and the last row pointer for the fill. Renderer table slot `+0xb8` (0x74c560); one call site, `cel_dispatch` at 0x6c8c3a, and one data reference (XrefsTo, measured 2026-12-18) | no counterpart found in the tree (measured 2026-12-18) |

`tools/emu/gdi_rect_mode_draw.py` maps the PE image, installs a 40x24 buffer at `[0x7c9154]` with the
width and height at `[0x7c9138]` / `[0x7c913c]`, a palette object at `[0x7c9150]` whose six entries
hold three distinct 64k tables and three distinct 256-entry tables, hooks the fatal reporter
`FUN_00408a60`, and leaves the dispatch `FUN_006c8250`, the answer routine `FUN_00408090` and the
fill `FUN_00681ef0` running for real. The model predicts the 4096 working bytes, the result and ESP.
26 fixed cases cover the six table modes, the fill, the mode words past the table, the four clamp
edges, the two flat arms, the fatal arm and the colour masking above a byte; 24 planted model defects
are each caught by a fixed case at the default count and at `--count 1` (run 2026-12-18). The
generated cases keep `x1 >= x0` and skip mode 13, the one mode above 6 whose kind word pairs 1 with
the null table.
