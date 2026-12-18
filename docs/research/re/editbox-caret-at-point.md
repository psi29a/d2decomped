# editbox_caret_at_point — FUN_004fe3b0, the caret of a mouse point or a key lands on a character

One function per row here; tables sorted by address. Verified with tools/emu/editbox_caret_at_point.py.

| address | name | what the disassembly shows |
|---|---|---|
| 0x004fe3b0 | editbox_caret_at_point | Two stack words on a `{control, message id}` pair, RET 0xc: the control must be a kind-1 box whose handle answers the two mask words at 0x6ce270 and 0x6ce268, else the answer is 0; focus_control_set takes the box, +0x280 clamps the point into the padding, a point outside `[-pad_l, right - pad_l) × [-pad_r, bottom - pad_r)` leaves the box alone, and the screen line holding y is walked against `right - 2*pad_l` with a `'_'` width added so the caret at +0x25c lands on the character whose prefix width first reaches x. The tail keeps or drops the selection at +0x54/+0x58, a record whose message word reads 0x201 sets +0x280, and the callback at +0x34 answers |

## Signature and the record

- `FUN_004fe3b0(record, x, y)` with `RET 0xc` (0x4fe6fc and the null-callback exit at
  0x4fe705 both pop nothing extra). EBX takes `[record]` at 0x4fe3bd and is kept in
  `[EBP-0x18]`; the second word of the record is the message id, read once at 0x4fe6d9.
- `XrefsTo 0x4fe3b0` on 2026-12-18 lists two call sites: `0x4fe766` in
  `d2d_editbox_click_at` (editbox_click_at, FUN_004fe710) and `0x4ff1af` in
  `FUN_004ff050` (editbox_key). src-editbox-caret.md records the two sites in
  editbox_key: both gate on bit 3 of +0x260 and push y first with x below it.
- The box fields used: +0x00 the kind word, +0x08 the window handle, +0x14/+0x18 the right
  and bottom edges, +0x34 the callback, +0x40/+0x44 the left and top padding, +0x54 the
  selection anchor, +0x58 the selection end, +0x5c the inline text, +0x25c the caret index,
  +0x270 the font and +0x280 the flag this function both reads and sets.

## The guards, the focus and the clamp

- A null control runs the internal error path with the line 0x74e (0x4fe3c6:
  assert_caller_address, then FUN_00408a60 with the name at 0x6cc837, then crt_exit(-1));
  a first word other than 1 takes the same three calls with the line 0x74f by a `JMP` back
  into 0x4fe3cb.
- The handle at +0x08 is tested against the dwords at 0x6ce270 and 0x6ce268 (0x4fe3f4 and
  0x4fe400); either test clear jumps to 0x4fe6ff, where `XOR EAX,EAX` makes the answer 0.
- focus_control_set (FUN_004f91c0) is called at 0x4fe40f with the **box** pushed at
  0x4fe40e, three words behind the two saved registers.
- With +0x280 set, x is clamped into `[+0x40, [+0x14] - [+0x40] - 1]` (0x4fe420..0x4fe445)
  and y into `[+0x44, [+0x18] - [+0x44] - 1]` (0x4fe447..0x4fe471), and each clamped value is
  written back into its argument slot at `[EBP+0xc]` / `[EBP+0x10]`.

## The point outside the box

- Four signed tests follow at 0x4fe476..0x4fe4a8: `x < -pad_l`, `x >= right - pad_l`,
  `y < -pad_r`, `y >= bottom - pad_r`. Any of them jumps to 0x4fe6d6, which is past the walk
  and past the selection tail: the message store and the callback still run, the box keeps its
  caret and its selection words.

## The line walk

- set_font takes `[box+0x270]` at 0x4fe4b4. A single `'_'` (word 0x5f written at `[EBP-0x10]`)
  goes through vector_ctor_iterator (FUN_00403040, functor 0x42f530) and narrow_to_wide
  (FUN_00526f20, two units) into `[EBP-0x20]`, and FUN_00501820 measures it into `[EBP-0x28]`.
- The text at +0x5c is narrowed by FUN_00526f70 into `[EBP-0x12c]` with a count of 0x100
  (0x4fe4e9..0x4fe4f7); that buffer is the base the caret index is measured from. FUN_00501a40
  gives the line height into `[EBP-0x8]`, the limit `[+0x14] - 2*[+0x40]` into `[EBP-0x2c]`,
  the placed flag `[EBP-0x24]` is cleared and the remembered caret `[EBP-0x14]` is set to -1.
  A NUL first byte jumps straight to 0x4fe684.
- Per screen line (0x4fe540) the narrow character is staged at `[EBP-0x22c]`, the line is
  rebuilt wide at `[EBP-0x42c]` through narrow_to_wide, and FUN_005017d0 measures the units
  **before** the staged one (`EDX = ESI`, 0x4fe5a5..0x4fe5ad). That width plus the `'_'` width
  above the limit sets the wrapped flag `[EBP-0x1c]` and ends the line without consuming the
  character (0x4fe5c9), so the character stays staged in the buffer but opens the next line;
  on a wrapped line the consumed length is therefore one less than the buffer length. A NUL, a CR or an LF ends the
  line; a CR is then skipped, together with an LF behind it (0x4fe65c..0x4fe66c).
- The line holding y (`acc <= y < acc + line height`, 0x4fe5d0..0x4fe5e1) runs the caret search
  at 0x4fe5e3..0x4fe627: the index starts at 1, and while x stays above the measured prefix and
  the index is not past the consumed length it increments and measures again; the test is
  `index > consumed` before the increment, so the final measured count can be consumed + 1 and
  the caret lands at index - 1. The remembered
  caret takes the old +0x25c, and +0x25c takes `(line start - text base) + index - 1`
  (0x4fe632..0x4fe644), the first part being a pointer subtraction against `[EBP-0x12c]`.
- A walk that places no caret takes 0x4fe684: the remembered caret is the old +0x25c and
  +0x25c becomes wide_length(text) (FUN_00526800 on `box+0x5c`).
- The jump pair at 0x4fe65f and 0x4fe678 leaves both the position and the accumulator untouched
  when a line opens with a bare LF, the shape bugs.md #159 records for editbox_caret_pos. The
  oracle draws its texts from `a`, `b`, `c`, CR LF and CR, so no case reaches that path.

## The selection tail and the answer

- 0x4fe69b calls GetKeyState through the slot at 0x6cc45c with 0x10. Bit 15 of the answer, or
  +0x280 set, keeps the selection; otherwise 0x4fe6cf calls FUN_004fdcc0 with the box, which
  clears +0x54 to -1 and +0x58 to 0.
- Keeping: a remembered caret of -1 also drops to 0x4fe6cf. Otherwise +0x54 takes the
  remembered caret when it still reads -1 (0x4fe6bb..0x4fe6c1) and +0x58 takes the caret at
  +0x25c (0x4fe6c4).
- 0x4fe6d6 reads `[record+4]`: 0x201 stores 1 into +0x280. The callback at +0x34 then runs with
  the record pushed (0x4fe6f5) and its EAX is the answer; a null callback takes 0x4fe6ff, so
  the answer is 0 and the record pointer is not returned.

## Oracle notes

- tools/emu/editbox_caret_at_point.py plants the box and the record and hooks the callback, the
  two assert helpers and crt_exit, focus_control_set (pinned to the box), set_font (pinned to
  the font id at +0x270), the line height, wide_length (pinned to `box+0x5c`) and both measures.
  The measure stand-ins read the frame buffers through EBP and compute widths from the scripted
  glyph table; each event logs the prefix count and resulting width, not the character units, so
  different contents with equal widths log the same. The callback hook is pinned to the record
  pointer. The GetKeyState slot is replaced per case to set and clear bit 15. The rig compares the event log with the return value and the four box
  words the call may change. Twenty-one mutants planted in the model are caught at --count 1 and
  at the default count (run 2026-12-18: `cd tools/emu && .venv/bin/python editbox_caret_at_point.py
  --exe /path/to/game.exe --mutation-check`).
