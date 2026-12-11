# Isometric tile box outline — game.exe 1.14d

`FUN_004dc580` (0x4dc580..0x4dc70e, 399 bytes, plain `RET`) draws the outline of
an isometric tile: four `renderer_line` edges and the tile's rect. It takes its
object in ECX and reads only the two u16 words at `+0x8c`/`+0x8e` (tile x and
y); `FUN_00643260` rewrites them in place into the 2:1 isometric screen
coordinates X = (x - y) << 4 and Y = (x + y) * 8. The screen offsets come from
the two leaf getters `FUN_0045afd0` (`[0x7a5208] - 8`) and `FUN_0045afc0`
(`[0x7a520c] - [0x7a5214]`), which take no arguments.

Stack note: the two `PUSH 0xff` words and the four coordinate words of a segment
are pushed before that segment's `renderer_line` call, which pops the six words with
`ret 0x18`; the leaf getters called in between are plain-`RET` reads and leave
the pending words alone. The four segments therefore hand the renderer
`(x2, y2, x1, y1, 0xff, 0xff)` as `[esp+4]..[esp+0x18]`, with these offsets on
(X, Y): `(+0x10, +8, 0, 0)`, `(-0x10, +8, 0, 0)`, `(0, +0x10, -0x10, +8)` and
`(0, +0x10, +0x10, +8)`. The tail asks `FUN_00620650`/`FUN_006206b0` for the
tile rect's origin, shifts each by the same offsets, and calls
`renderer_rect_mode` with `(x, y, x + 4, y + 4, 0xff, 5)`. The function has no
call site in the image (`game-calls.tsv` lists no caller), so the name is
behavioural. d2d has no counterpart.

The only CRT contact is the null-object guard at the top (`PUSH 0x61`, the
assert trio, `CALL 0x681e09` at 0x4dc5a5). The oracle traps that address and
asserts the arm is not entered, so the 2026-12-10 skip ("CRT on its traced
path") does not apply to a plausible entry.

| Address | Name | Evidence |
|---|---|---|
| `FUN_004dc580` | `iso_box_outline_draw` | ECX the object, plain `RET`. Two u16 words at `+0x8c`/`+0x8e` are rewritten by `FUN_00643260` to `(x - y) << 4` and `(x + y) * 8`; offsets `a = [0x7a5208] - 8` and `b = [0x7a520c] - [0x7a5214]` come from `FUN_0045afd0`/`FUN_0045afc0`. Four `FUN_004f6380` (`renderer_line`, `ret 0x18`) calls with `(x2, y2, x1, y1, 0xff, 0xff)` and the `+0x10/+8/-0x10` offsets listed above, then `FUN_00620650`/`FUN_006206b0` on the same object and a `FUN_004f6300` (`renderer_rect_mode`) call with `(x, y, x + 4, y + 4, 0xff, 5)`; the tail returns the renderer's answer. A null ECX takes the fatal `CALL 0x681e09` at 0x4dc5a5 (line 0x61), trapped and not entered by the oracle. The 399 bytes come from the PE image at 0x4dc580..0x4dc70e (read 2026-12-11). Run: `tools/emu/iso_box_outline_draw.py --mutation-check` (2026-12-11) |
