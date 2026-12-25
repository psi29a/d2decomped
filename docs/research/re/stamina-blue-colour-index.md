# The stamina bar's blue palette index, `FUN_00497290`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x497290 0x4972b0`, `Disasm 0x4fb180 0x4fb1c0`,
`Disasm 0x4975c0 0x497680`, `XrefsTo 0x497290` and `XrefsTo 0x7befe4` on
2026-12-22. The oracle is `tools/emu/stamina_blue_colour_index.py`; it runs
game.exe's own code with the palette search hooked:

```sh
cd tools/emu && .venv/bin/python stamina_blue_colour_index.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00497290` | `stamina_blue_colour_index` | No stack word: asks the nearest-palette search for blue (0, 0, ff) through three pushed colour words and stores the answer's low byte into `DAT_0x7befe4` | no counterpart found in d2d (not compared) |

## The twenty bytes

```
PUSH 0xff                 ; 68 ff 00 00 00   b = 0xff, this word lands at [ESP+8]
PUSH 0x0                  ; 6a 00            g = 0
PUSH 0x0                  ; 6a 00            r = 0, the last push is the first argument
CALL 0x004fb180           ; e8 e2 3e 06 00   the nearest-palette search, answer in AL
MOV byte ptr [0x007befe4],AL ; a2 e4 ef 7b 00
RET                       ; c3
```

`FUN_004fb180(r, g, b)` is the nearest-palette search automap.md:207 documents, and
its argument order is (R, G, B) as automap.md:210-213 records from a playtest. It
ends `RET 0xc` (`Disasm 0x4fb180 0x4fb1c0`), so it cleans its own three colour words
and this function leaves the stack exactly as it found it. char-panel.md:478 names
the three colours the stamina bar works with — red (ff, 0, 0), gold (f4, c0, 4c) and
blue (0, 0, ff) — and this setter is the blue one of the three; its siblings are
`FUN_00497250` (red into `DAT_0x7befba`, stamina-red-colour-index.md) and
`FUN_00497270` (gold into `DAT_0x7befbb`).

## Who reads the byte

| Site | Function | What it does with it |
|---|---|---|
| 0x49763b | `FUN_004975b0`, the stamina bar of char-panel.md:478 | Loads `DAT_0x7befe4` after the branch at 0x497624..0x49763a has decided the bar is past maximum or in state 0x18, which is the case that doc reads as drawing it blue |

The other two references to `DAT_0x7befe4` are writes: this setter and the same
three setters inline inside `FUN_004975b0` (red into 0x7befba, gold into 0x7befbb,
blue into 0x7befe4 at 0x4975e1..0x497618). `XrefsTo 0x497290` on 2026-12-22 lists
two callers, `ui_colours_init` (`FUN_00452130`, names.tsv) at 0x452153 and
`d2d_loading_screen_end` (`FUN_004547b0`, names.tsv) at 0x454806.

## The oracle

`tools/emu/stamina_blue_colour_index.py` hooks `FUN_004fb180` with three stack
words, so neither the palette walk nor any game data runs, and records the three
colour words it receives. Each case fills an eight-byte window starting at
`DAT_0x7befe4` with a pattern that is not the index the hook answers, calls the
setter and compares the recorded colours, the window afterwards, EAX, the return
word and ESP against the model. Fixed cases use indices of 0, 1, 0x7f, 0x80, 0xfe
and 0xff plus three values whose upper bits reach past the stored byte; random cases
draw the rest from `--seed`. Eleven mutations are caught at the default count and at
`--count 1`: the colour order rotated to (b, g, r), a red the setter does not ask
for, the search not called or called twice, the answer dropped, the store carrying
EAX's upper bits, a four-byte store instead of the byte one, the global one byte up
or down, the return word missing and ESP off by four after the `RET`.