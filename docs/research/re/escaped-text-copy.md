# escaped_text_copy — FUN_004113e0 (game.exe 1.14d)

`FUN_004113e0` (`0x4113e0..0x411540`, `RET 8`) is the escaped-text copy the
annotated stack dump uses to render a value as text. ECX is the output buffer,
EDX the text, and the stack carries a room and a quote byte. `XrefsTo` measured
one call site on 2026-12-28: `0040c054 -> 004113e0 in FUN_0040bcf0`, the dump
itself, which prints a symbol's bytes as `%s='%s'`. exceptions.md already
records this function from that side; this doc records its own rules.

## The copy

A null output buffer runs the assert trio (FUN_00408090 with line 0xc0,
FUN_00408a60 with the string at 0x6cc837, then `exit(-1)` through FUN_00681e09).
A null text calls snprintf (FUN_00413a40) with the destination, the room and the
`"<NULL>"` format at 0x6cec98, then returns the buffer.

With a real text the budget is `room - 1`, which leaves one unit for the terminating NUL. A
room of 0 jumps straight to the epilogue and leaves the buffer untouched. A
non-zero quote byte is written first while the budget lasts, and again after the
copy while budget remains. The copy then walks the text: each source byte is
charged against the budget as it is read, before the byte is judged. A byte
signed below 0x20 becomes `\r`, `\n`, `\t` or `\xHH`; the remaining bytes are
stored through. The backslash marker goes down before the room is checked, and the
budget is tested against zero before its second decrement, so a named escape
costs two units and a hex escape costs four while a plain byte costs one. When
fewer than two budget units are left the hex form bails out of the loop whole,
which is why a `\xHH` can vanish while an earlier plain byte stays. A NUL in the
text ends the copy where the loop sees it.

The epilogue writes the terminating NUL unconditionally, then reports internal
error 0x100 when the budget ended negative and 0x101 when the written run
including the NUL exceeds the room; both go through the assert pair and
`exit(-1)`.

## The two error branches

For any nonnegative room, neither report can fire, and the copy's own guards
are why. A negative room (stack word 0xffffffff) makes the budget negative
before the loop and reports 0x100; whether the caller can pass one is not
established here. A
plain byte charges one unit and writes one byte, a named escape charges two and
writes two, and a truncated `\xHH` charges two units (the source byte plus the
marker) while writing only the marker. That last case is what keeps the written
run at or below the room on each of those paths, so the length check at
`00411518` sees no positive difference and the budget ends at zero or above.

## Oracle

`tools/emu/escaped_text_copy.py` runs game.exe 1.14d's own code: each case
preloads the output buffer with filler, plants a text and a room, calls
FUN_004113e0 and reads the whole buffer back. snprintf, the assert pair and the
fatal exit are hooked so an error case is observed instead of ending the run,
and the post-call ESP is checked against the `RET 8` frame. Twenty fixed cases
cover the empty text, a null text, rooms of 0, 1, 2 and 3, named escapes, high
bytes, three `\xHH` into a room of six, texts that fill and overfill a room,
escapes straddling the budget and quote pairs; random cases draw from a mixed
byte pool.

Ten mutants are planted in the model: `escape_no_marker`, `escape_upper_hex`,
`escape_unsigned_test` (the signed compare at `00411468` turned unsigned, so
0x80 and up stay plain), `escape_size_full`, `budget_off_by_one`,
`quote_after_only`, `quote_before_ignored`, `null_text_dropped`,
`nul_not_written` and `zero_room_nul`. Each is caught at the default count and
at `--count 1`. The two error branches carry no mutant of their own because of
the unreachability above; a random sweep over the whole 0..255 byte pool, texts
up to length 49 and rooms up to 399 measured a maximum `len(out) - room` of 0
and a minimum end budget of 0, which is what the guards predict.

Trace date: 2026-12-28.