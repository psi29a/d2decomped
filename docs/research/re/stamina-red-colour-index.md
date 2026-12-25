# The stamina bar's red palette index, `FUN_00497250`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x497250 0x4972a0`, `Disasm 0x4fb180 0x4fb1c0`,
`Disasm 0x4975c0 0x497680` and `XrefsTo 0x497250`, `XrefsTo 0x7befba` on
2026-12-22. The oracle is `tools/emu/stamina_red_colour_index.py`; it runs
game.exe's own code with the palette search hooked:

```sh
cd tools/emu && .venv/bin/python stamina_red_colour_index.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00497250` | `stamina_red_colour_index` | No stack word: asks the nearest-palette search for red (0xff, 0, 0) through three pushed colour words and stores the answer's low byte into `DAT_0x7befba` | no counterpart found in d2d (not compared) |

## The twenty bytes

```
PUSH 0x0                  ; 6a 00        b = 0
PUSH 0x0                  ; 6a 00        g = 0
PUSH 0xff                 ; 68 ff 00 00 00   r = 0xff, the last push is the first argument
CALL 0x004fb180           ; e8 22 3f 06 00   the nearest-palette search, answer in AL
MOV byte ptr [0x007befba],AL ; a2 ba ef 7b 00
RET                       ; c3
```

`FUN_004fb180(r, g, b)` is the nearest-palette search automap.md:207 documents, and
its argument order is (R, G, B) as automap.md:210-213 records from a playtest. It
ends `RET 0xc` (`Disasm 0x4fb180 0x4fb1c0`), so it cleans its own three colour words
and this function leaves the stack exactly as it found it. char-panel.md:478 names
the three colours the stamina bar works with — red (ff, 0, 0), gold (f4, c0, 4c) and
blue (0, 0, ff) — and this setter is the red one of that three; its siblings are
`FUN_00497270` (gold into `DAT_0x7befbb`) and `FUN_00497290` (blue into
`DAT_0x7befe4`), each with the same shape.

## Who reads the byte

| Site | Function | What it does with it |
|---|---|---|
| 0x4975d6 | `FUN_004975b0`, the stamina bar of char-panel.md:478 | Tests `DAT_0x7befba` for zero; when it is zero, at 0x4975e1..0x497618 it recomputes its three colours inline — red into 0x7befba, gold into 0x7befbb, blue into 0x7befe4 — so the byte doubles as an initialisation flag |

The two other readers of `DAT_0x7befba` are writes: the same three setters inside
that function and this one. `XrefsTo 0x497250` on 2026-12-22 lists two callers,
`ui_colours_init` (`FUN_00452130`, names.tsv) at 0x452144 and
`d2d_loading_screen_end` (`FUN_004547b0`, names.tsv) at 0x4547f7; both run the
colour setups once the UI or a loading screen finishes.

## The oracle

`tools/emu/stamina_red_colour_index.py` hooks `FUN_004fb180` with three stack words,
so neither the palette walk nor any game data runs, and records the three colour
words it receives. Each case fills an eight-byte window starting at
`DAT_0x7befba` with a pattern that is not the index the hook answers, calls the
setter and compares the recorded colours, the window afterwards, EAX, the return
word and ESP against the model. Fixed cases use indices of 0, 1, 0x7f, 0x80, 0xfe
and 0xff plus three values whose upper bits reach past the stored byte; random cases
draw the rest from `--seed`. Eleven mutations are caught at the default count and at
`--count 1`: the colour order rotated to (b, g, r), a green added, the search not
called or called twice, the answer dropped, the store carrying EAX's upper bits, a
four-byte store instead of the byte one, the global one byte up or down, the return
word missing and ESP off by four after the `RET`.