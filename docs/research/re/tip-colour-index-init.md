# The tip colour index, `FUN_00499e10`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x499e10 0x499e24`, `Disasm 0x452130 0x452180`,
`Disasm 0x4547d0 0x454820`, `Disasm 0x49ab70 0x49ac10`, `Disasm 0x49b270 0x49b2d0`,
`XrefsTo 0x499e10` and `XrefsTo 0x7bf034` on 2026-12-22. The oracle is
`tools/emu/tip_colour_index_init.py`; it runs game.exe's own code with the palette
search hooked:

```sh
cd tools/emu && .venv/bin/python tip_colour_index_init.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00499e10` | `tip_colour_index_init` | No stack word: asks the nearest-palette search for red (ff, 0, 0) through three pushed colour words and stores the answer's low byte into `DAT_0x7bf034`, the slot the tip code loads as its palette index | no counterpart found in d2d (not compared) |

## The twenty bytes

```
PUSH 0x0                  ; 6a 00            b = 0, this word lands at [ESP+8]
PUSH 0x0                  ; 6a 00            g = 0
PUSH 0xff                 ; 68 ff 00 00 00   r = 0xff, the last push is the first argument
CALL 0x004fb180           ; e8 62 13 06 00   the nearest-palette search, answer in AL
MOV byte ptr [0x007bf034],AL ; a2 34 f0 7b 00
RET                       ; c3
```

`FUN_004fb180(r, g, b)` is the nearest-palette search automap.md:207 documents, and
its argument order is (R, G, B) as automap.md:210-213 records from a playtest. It
ends `RET 0xc`, so it cleans its own three colour words and this function leaves the
stack exactly as it found it. char-panel.md:478 names red as (ff, 0, 0), which are
the same three words `FUN_00497250` (stamina-red-colour-index.md) pushes; what makes
this setter a different function is the byte it caches, `DAT_0x7bf034`, and not its
colour.

## The slot and the callers

`XrefsTo 0x7bf034` on 2026-12-22 lists three writers of that byte besides readers:
this setter, `FUN_00499e30` — `black_index_init` of ui-module-frontier.md:148, which
pushes three zero words and so asks for the palette's black — and 0x49abfb inside
`party_hover_tips` (names.tsv), which likewise pushes three zeros through the same
search. Two sites load it as the palette index they push to `FUN_0046efd0`:

| Site | Function | What it does with it |
|---|---|---|
| 0x49ab84, 0x49ab94 | `FUN_0049aaf0`, the tip box `party_tip_text` (names.tsv) draws | Moves the byte into EAX or EDX and pushes it next to the box's coordinates |
| 0x49b2ac | `FUN_0049b030` | Loads it into ECX and pushes it with a mode of 2 |

`XrefsTo 0x499e10` on 2026-12-22 lists two callers: `ui_colours_init`
(`FUN_00452130`, names.tsv) at 0x452135 and `loading_screen_end` (`FUN_004547b0`,
names.tsv) at 0x4547e8. Both sequences run the same list of colour setters, and in
each one this call is followed two instructions later by `black_index_init`, which
writes the same byte — so within those callers the value this setter leaves there
does not survive (the observations come from `Disasm 0x452130 0x452180` and
`Disasm 0x4547d0 0x454820`).

## The oracle

`tools/emu/tip_colour_index_init.py` hooks `FUN_004fb180` with three stack words, so
neither the palette walk nor any game data runs, and records the three colour words
it receives. Each case fills an eight-byte window starting at `DAT_0x7bf034` with a
pattern that is not the index the hook answers, calls the setter and compares the
recorded colours, the window afterwards, EAX, the return word and ESP against the
model. Fixed cases use indices of 0, 1, 0x7f, 0x80, 0xfe and 0xff plus three values
whose upper bits reach past the stored byte; random cases draw the rest from
`--seed`. Twelve mutations are caught at the default count and at `--count 1`: the
colour order rotated to (b, g, r), the black triple `black_index_init` asks for, the
search not called or called twice, the answer dropped, the store carrying EAX's
upper bits, a four-byte store instead of the byte one, the global one byte up or one
byte down or four bytes over in the same block, the return word missing and ESP off
by four after the `RET`.
