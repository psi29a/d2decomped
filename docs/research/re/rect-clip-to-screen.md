# Screen-rect clip helper — game.exe 1.14d

`FUN_00511e80` (0x511e80..0x511fac, 301 bytes) and `FUN_006c8380`
(0x6c8380..0x6c84ac, the same 301 bytes emitted a second time) are draw-side
clip helpers:
EAX the rectangle, EDX the object whose four edge getters it calls, ECX the
incoming x origin, and two stack words (the y origin, then the output
pointer). It clamps the rectangle `{x0, x1, y0, y1}` against the screen bounds
at `[0x7c9138]`/`[0x7c913c]`, folds in the origin plus the four getter
answers, and answers 1 with the output untouched (the rectangle misses the
screen) or 0 after writing four clipped coordinates. Its only CRT contact is
the fatal `CALL 0x681e09` reached when the computed last coordinate is not
positive; the oracle traps that call and asserts the arm is not entered, so
the skip cause recorded on 2026-12-10 ("CRT on its traced path") does not
apply to the paths a plausible entry takes. d2d has no counterpart.

The two ranges differ in exactly 20 bytes: the operand bytes of the five
`CALL rel32` fields and the two pushed line numbers (0xab at 0x511f75 against
0xd1 at 0x6c8475). `tools/emu/rect_clip_to_screen.py` asserts that difference
before running either address, and runs both against one model. Each address
has its own call site: `game-calls.tsv` rows `00512250` -> `00511e80` and
`006c8750` -> `006c8380`.

The four getters are game code in the 0x601xxx band: each returns one dword of
the object it is handed, `[obj+4]`, `[obj+8]`, `[obj+0xc]`, `[obj+0x10]`, and
each null-checks its argument before reading (`FUN_006018c0` line 0x57b and
its three siblings). The oracle runs them as recording stand-ins: the object
pointer and the call order are then observable, which is the wiring the model
has to reproduce.

| Address | Name | Evidence |
|---|---|---|
| `FUN_00511e80` | `rect_clip_to_screen` | EAX rectangle `{x0, x1, y0, y1}` (dwords at +0, +4, +8, +0xc), EDX the getter object, ECX the x origin, two stack words (`[ebp+8]` the y origin, `[ebp+0xc]` the output), `ret 0x8`. `lo = max(x0, 0)` through `SETLE`/`SUB 1`/`AND`, `hi = min(x1, [0x7c9138])` by a signed `JL`; a `lo > hi` miss returns 1. Then `x = [ebp+8] + FUN_00601920(obj)`, refused by `JGE` when `x >= hi`, and `FUN_006018c0(obj) + x < lo` refused by `JL`. The same shape on y (`max(y0,0)`, `min(y1, [0x7c913c])`, `top = ECX + FUN_00601950(obj)`, `top < lo` and `top - FUN_006018f0(obj) > hi` both refused). On a hit it writes `{lo, hi, 0 or top - hi - 1, last}` where `last` is `FUN_006018f0(obj) - *+8` when `top - f2 >= lo`, else `top - *+8 - lo + 1`; a `last` that is not positive takes the fatal `CALL 0x681e09` (line 0xab), which the oracle traps and does not see. The 301 bytes come from the PE image at 0x511e80..0x511fac (read 2026-12-11); the one call site is the `game-calls.tsv` row `00512250` -> `00511e80`, which `FUN_00512250` reaches at 0x512288. Run: `tools/emu/rect_clip_to_screen.py --mutation-check` (2026-12-11) |
| `FUN_006c8380` | `rect_clip_to_screen_dup` | The same routine as `FUN_00511e80`: 301 bytes whose only differences are the five `CALL rel32` operands and the pushed line number (0xd1 against 0xab), asserted byte by byte by the oracle before it runs either address. Same registers (EAX rectangle, EDX getter object, ECX x origin, two stack words, `ret 0x8`), same clamps to `[0x7c9138]`/`[0x7c913c]`, same four `[obj+4..0x10]` getters, same fatal `CALL 0x681e09` on a non-positive last coordinate, trapped and not entered. `game-calls.tsv` row `006c8750` -> `006c8380` is its only call site. Run: `tools/emu/rect_clip_to_screen.py --mutation-check` (2026-12-11) |
