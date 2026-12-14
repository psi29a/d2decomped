# FUN_004fdff0 — `editbox_caret_pos`

A kind-1 editbox arrives in EBX and two output pointers arrive on the stack
(`RET 0x8`): a slot for the caret x and a slot for the caret y. The function walks
the box text one screen line at a time, measuring each line against the box width,
keeps the line and the column that hold the caret index, converts that pair into
coordinates inside the box, clamps both against the box padding and hands back the
clamped y in EAX. A box whose text is empty, or whose caret index the walk does not
land on, leaves the two slots at `-1` and the function returns `-1`.

## The control

The first word of the control must read `1`, and the pointer must be non-null, else
the internal error raises with the file string at 0x6cc837 on line 0x648 or 0x64a and
the fatal exit follows. The offsets below are the ones this function reads; the
`editbox_*` rows in `src-frontier.md` describe the same family.

| Offset  | Field   | Role                                                          |
|---------|---------|---------------------------------------------------------------|
| +0x0    | kind    | must read 1                                                     |
| +0xc    | left    | the box left edge, and the origin the caret x is measured from   |
| +0x10   | top     | the box top edge                                                 |
| +0x14   | right   | the box right edge, with the width limit derived from it         |
| +0x18   | bottom  | the box bottom edge, with the height limit derived from it       |
| +0x40   | pad_l   | the left padding, doubled into the width limit                   |
| +0x44   | pad_r   | the right padding, doubled into the height limit                 |
| +0x5c   | text    | the wide text, up to 0x100 16-bit units (0x200 bytes)            |
| +0x25c  | caret   | the caret index in the text, a byte offset                       |
| +0x270  | font    | the font id, pushed into `set_font` before any measuring         |

`editbox_has_selection` (004fdc70) reads +0x54 and +0x58 for the selection pair, and
the caller copies +0x25c into both, which is the evidence that +0x25c holds the caret
index rather than a pixel position.

## The caller

`FUN_004ff050` is the only caller, and it reaches the function from two sites. Both
sites gate on bit 3 of +0x260 and then push the two slots, y first and x below
it (x at the lower address), so arg0 is the x slot and arg1 the y slot. After the call
each site reads the font line height through `set_font`'s sibling and hands
`x` and `y ± lineheight` to `FUN_004fe3b0` with the control, which is the caret
placement the caller draws.

## The frame

The prologue is `PUSH EBP; MOV EBP,ESP; SUB ESP,0x684` and it pushes ESI and EDI. The
frame holds four buffers and eight words:

| Slot        | Name        | Role                                                          |
|-------------|-------------|---------------------------------------------------------------|
| EBP-0x684   | BUF_A       | 0x268 bytes, the `wide_copy` target; written, not read back     |
| EBP-0x42c   | BUF_B       | 0x200 bytes, the current line as wide characters                |
| EBP-0x22c   | BUF_C       | 0x100 bytes, a scratch wide buffer, zeroed per character        |
| EBP-0x12c   | BUF_D       | 0x100 bytes, the narrow text converted once up front            |
| EBP-0x1c    | W           | `left + pad_l`, the x the caret reports for a line start        |
| EBP-0x10    | X0          | the baseline anchor, see below                                  |
| EBP-0xc     | cur         | the running y of the line being measured                        |
| EBP-0x28    | base        | the width of `L"_"`, added to each line width                   |
| EBP-0x2c    | limit_x     | `right - 2*pad_l`                                               |
| EBP-0x14    | limit_h     | `bottom - 2*pad_r`                                              |
| EBP-0x24    | lineheight  | the font line height                                            |
| EBP-0x8     | flag        | 1 when the line overflowed the width; reused as `cur - X0`      |
| EBP-0x4     | cursor      | the line start, the caret pointer, or the walk position         |

The anchor X0 is `lineheight + pad_r - bottom + top`, built at 0x4fe04d..0x4fe060, and
the walk condition is `signed(cur - X0) < signed(limit_h)`. With the padding at zero
the line-height term stays: `cur - lineheight + bottom - top < bottom` (it cancels
only on the right-hand side, not in `X0`), so the loop stops at the box bottom edge
only when the accumulated height reaches it.

The measuring pair is worth spelling out. `narrow_to_wide` (00526f20) converts one
byte, and the code builds `L"_"` as the two-word unit `0x5f, 0`, converts it and
measures it through `set_font`'s measuring sibling (005017d0) with the count 2; that
result is the base width. Each line is then measured the same way over its length and
the base is added before the comparison with `limit_x`.

## The disassembly

Rows follow the code from top to bottom.

| Address    | Instruction                                          | Role                                              |
|------------|------------------------------------------------------|---------------------------------------------------|
| 0x4fdff9  | `TEST EBX,EBX` then the line 0x648 assert             | the control pointer                               |
| 0x4fe01c  | `CMP dword ptr [EBX],0x1` then the line 0x64a assert  | the kind gate                                     |
| 0x4fe02a  | `STOSD.REP` of 0x96 dwords                            | BUF_A zeroed                                      |
| 0x4fe03f  | `CALL 0x502ef0` with +0x270                           | `set_font`                                        |
| 0x4fe04a  | `[EBP-0x1c] = left + pad_l`                           | W                                                 |
| 0x4fe060  | `[EBP-0x10] = lineheight + pad_r - bottom + top`      | the anchor X0                                     |
| 0x4fe06b  | `CALL 0x5267e0`                                      | `wide_copy` of the text into BUF_A                |
| 0x4fe088  | `CALL 0x526f20` on `L"_"`, then `CALL 0x5017d0`       | the base width, into EBP-0x28                     |
| 0x4fe0b9  | `CALL 0x526f70` with 0x100                            | the text into BUF_D, narrow                       |
| 0x4fe0fb  | `MOV dword ptr [ECX],0xffffffff`, same for the y slot | the two slots preset to -1                        |
| 0x4fe10a  | `JZ 0x4fe2d2` on the first byte of BUF_D              | an empty text goes straight to the epilogue       |
| 0x4fe11b  | `CMP EDX,EAX`, `JGE 0x4fe2d2`                         | the walk gate, signed                             |
| 0x4fe13d  | `CALL 0x681ef0` with 0x100                            | BUF_C cleared                                     |
| 0x4fe150  | `CMP AL,0xd` / `CMP AL,0xa`                           | a CR or LF ends the line copy                     |
| 0x4fe185  | `CMP EAX,limit_x`, `JG 0x4fe199`                      | the width cut, signed, sets the flag              |
| 0x4fe1ac  | `CMP dword ptr [EDX],-0x1`                            | the caret was not yet placed                      |
| 0x4fe1bd  | `JL` and `CMP ECX,EDI`, `JG`                          | the caret index inside this line                  |
| 0x4fe1eb  | `CALL 0x5017d0` then `ADD EAX,EDI`                    | the caret x: the run width plus W                 |
| 0x4fe20b  | `JZ` on the flag, then `ADD EAX,ECX`                  | an overflowing line advances by a line height     |
| 0x4fe215  | `CMP byte ptr [ESI],0xd`                              | the break walk starts on a CR                     |
| 0x4fe22e  | `CMP byte ptr [ESI+0x1],0xa`                          | a CR followed by an LF consumes two units         |
| 0x4fe257  | `CMP dword ptr [EBX+0x25c],EDX`                       | the caret sits just past this break               |
| 0x4fe262  | `CMP EDI,[EBP-0x14]`, `JGE`                           | the break is inside the height limit              |
| 0x4fe2c3  | `CMP byte ptr [ESI],0x0`, `JNZ 0x4fe112`              | the NUL ends the walk                             |
| 0x4fe2d4  | `CMP EAX,-0x1`, `JZ 0x4fe344`                         | no caret placed, return -1                        |
| 0x4fe2d9  | `SUB EAX,left`, `SUB EAX,0x1`                         | the caret x into box space                        |
| 0x4fe2ed  | `ADD dword ptr [EAX],EDX`                             | `bottom - top - 1` added to the caret y           |
| 0x4fe315  | `MOV dword ptr [ECX],EAX`                             | the clamped x stored back                         |
| 0x4fe342  | `MOV dword ptr [EDI],EAX`                             | the clamped y stored back, then `RET 0x8`         |

## The line copy

The copy at 0x4fe142..0x4fe197 steps one narrow byte at a time through BUF_D. For
each byte it clears BUF_C, writes the byte, converts it to wide with `narrow_to_wide`,
measures the single character and adds the base. When the sum reads above `limit_x`
the flag at EBP-0x8 goes to 1 and the byte is left in place: the walk stops extending
the line there and the character is picked up by the next round. A NUL, CR or LF ends
the copy without touching the flag.

Then comes the caret test. When the x slot still reads -1 and `caret - line start`
reads between 0 and the copied length, the run width of that many characters is
measured, W is added, and the pair (x, cur) lands in the two slots. The slot at
EBP-0x4 is rewritten to point at the caret character, which is what makes the
`caret - cursor` difference in the break walk a byte offset.

## The break walk

An overflowing line adds a line height and moves on. A line that ends on a CR enters
the block at 0x4fe21b, which walks the breaks until it meets something else. A CR
followed by an LF consumes two units and adds one line height; a lone CR consumes one
unit and adds one line height. After each break the code tests whether the caret index
equals the position just past the break and whether the accumulated `cur - X0` still
reads below `limit_h`; when both hold, the slots take W and the line y, and the walk
ends there. The flag word is what accumulates that difference, which is why the flag
has to be reloaded at 0x4fe232 and 0x4fe280.

Two shapes make the walk spin, and the oracle drives both on purpose. A bare LF is
consumed by nothing: the copy loop stops on it and the break walk requires a CR, so
the position stays put. A CR followed by another CR before the LF consumes the
second CR in single mode and leaves the LF behind, which lands the walk on the same
pair forever.

## The epilogue

The block at 0x4fe2d2 reads the x slot; when it still reads -1 the function returns
straight away with the two slots at -1. Otherwise the x slot loses `left + 1`, the y
slot gains `bottom - top - 1`, and each of the two is clamped: x between `pad_l` and
`right - pad_l - 1`, y between `pad_r` and `bottom - pad_r - 1`. Both clamps are a
max-then-min pair of signed comparisons, so a value outside the band is pulled to the
near edge and a value inside the band is left as it is. EAX carries the clamped y.

## The oracle

`tools/emu/editbox_caret_pos.py` runs game.exe against a Python transcription of the
function and compares the two slots, the returned word, the font the run left in
place, the bytes the narrowing helper wrote and the line-height reads. The two
collaborators that would need the real font are hooked: `set_font` and the line height
at 00501a40 return a fixed 13, the glyph measure at 005017d0 returns a width derived
from the character, and the three conversion helpers at 005267e0, 00526f20 and
00526f70 are replaced by Python equivalents that record what they wrote. Twenty-six
fixed cases cover the empty text, a caret on the first line, a caret past the last
break, a line that overflows the width, a CRLF pair, a lone CR, a caret sitting
exactly on `limit_h`, and five single-character boxes that pin the anchor, the width
limit and the two clamps; the random cases draw a text of up to twenty characters from
the printable range with CR and LF supplied by separate separators, a caret index and
a box rectangle. Thirty-three mutants — the anchor terms, the base width, the two
limits, the first gate, the width cut, the caret bounds, the caret x origin, the
overflow advance, the break walk step, the CR/LF handling and the two clamps — are
caught at the default count and at `--count 1` (run 2026-12-14: `editbox_caret_pos.py
--mutation-check`, with the default count and with `--count 1`).