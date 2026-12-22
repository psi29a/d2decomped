# Drawing wide text line by line

`FUN_00502190` (`0x502190..0x502273`, 227 bytes, plain `RET`) draws a wide
string glyph by glyph and answers nothing. stubs.md:179 lists it as the
orphan's callee — its only named caller is `font_call_502190` at
`0x5023a0`, which forwards its one stack word into EAX and leaves ECX and EDX
as they were (src-frontier.md:108) — and the text width family around it
(`text_width_sum` at `0x5017d0`, `text_width_widest_line` at `0x501840`)
measures with the same glyph finder this function blits through. Its clipped
sibling `text_draw_clipped` at `0x501fe0` shares the cel record and the line
rule and adds a clip limit; this one has none.

```
    ECX        the wide text (the cursor walks its words; see item 2)
    EAX        the starting y — line breaks step upward through it
    EDX        the starting x — each line break restores this value
```

## The reading

1. One call to `FUN_00526800` (`wide_length`, names.tsv:2084) counts the
   words before the first zero word, and a count of 0 leaves through the
   epilogue without drawing. The count is not a scan limit: the scan has no
   exit of its own (measured 2026-12-19 — an "ABC" text under a
   3M-instruction cap drew 81k glyphs without reaching its `RET`). The NUL word itself goes out
   as a glyph of code 0 like any other, so callers must keep the region after
   their strings sane; `text_draw_clipped` bounds its own scan with the count.
2. A 0x48-byte local is zeroed through `FUN_00681ef0` and its `+0x34` word
   pair takes the first dword of `*[DAT_0x841d88]` once, before the scan —
   the same field minipanel-anchor-draw.md and skill-button-cell-draw.md fill
   in their cel records on the way to the relay.
3. Per unit below 0x100 that is not a line break or a colour code: the glyph
   finder installed at `DAT_0x841da0` (src-frontier.md:68-69) looks the word
   up, its record's `+8` word becomes block `+0` (the cel), and the cel draw
   relay `FUN_004f6480` — six words to driver slot `+0x84`, RET 0x18
   (minipanel-anchor-draw.md) — receives (&block, x, y, -1, 5, 0). After the
   call x gains byte `+3` of the record: the glyph advance. Units of 0x100 and
   above take the same path straight through a `JNC`.
4. A line break (unit 0xa) draws nothing: the table entry at
   `DAT_0x841db0 + current_font*0x14` holds a pointer to the font record, and h
   is byte `+0xa` of that record (the current font id from `DAT_0x72dffc`,
   reloaded at each loop head), y steps by -15h/10 through an
   `IMUL 0x66666667` / `SAR 2` / sign-correction chain (measured: h=0x40 steps
   y by -96; the chain is truncation toward zero of -1.5h), and x returns to
   its entry value before one word is consumed.
5. A colour code swallows three words: `ADD [EBP-4],4` at `0x502203` runs on
   top of the cursor's own two, so a 0xff unit and the two words after it are
   skipped without drawing — the rule text_width_widest_line documents (its
   names.tsv row: "a unit `0xff` and the two after it add none") and that
   src-frontier.md:68-69 describes as "`0xff` then a digit in a string is a
   colour change". The digits change nothing here; no colour state exists in
   this function.

## The oracle

`tools/emu/text_draw_lines.py` points `0x841da0` at a stub it writes itself
(the approach text-width-sum.md records) that hands back one fake glyph record
per call and walks to the next, plants the text behind a single zero word, a
font record whose line height sits at `+0xa` with a different byte at `+0xb`,
and a source cell for block `+0x34`; it hooks `wide_length`, the block fill and
the relay. Because the scan has no end of its own, each case stops the run at
the relay call that draws the planted zero word: the hooked relay writes the
return magic over its own return address once the expected number of draws is
reached. It claims the ordered relay log with each 0x48-byte block snapshot,
the final x, y, ESI and EAX, the ESP depth at the stop and EIP at RET_MAGIC;
the empty-text case takes the clean-epilogue path instead. The nine planted
defects cover the marker not swallowing its words, the line break not
restoring x, the height read from `+0xb`, the step's sign flipped, the advance
read from `+2`, the cel word read misaligned at `+9`, the relay's trailing mode
word, the source dword dropped and the empty-text gate dropped.

    cd tools/emu && .venv/bin/python text_draw_lines.py --exe /path/to/game.exe --mutation-check

No counterpart in d2d: stubs.md keeps this function unported, and the src-frontier
row stays "not compared" beside `text_draw_clipped`.