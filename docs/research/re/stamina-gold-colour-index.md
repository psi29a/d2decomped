# The cached gold colour index, `FUN_00497270`

One-line summary: searches the game palette for the stamina bar's gold (0xf4, 0xc0, 0x4c)
and caches its index low byte at `DAT_007befbb`.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-23 with
`Disasm 0x497270 0x497288`, `Disasm 0x4fb180 0x4fb260`, `XrefsTo 0x497270` (two call
sites) and `XrefsTo 0x7befbb` (three references). The oracle is
`tools/emu/stamina_gold_colour_index.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python stamina_gold_colour_index.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_00497270` | `stamina_gold_colour_index` | Twenty-three bytes: pushes the gold triple's b, g and r constants (0x4c, 0xc0, 0xf4), calls the nearest-palette search `FUN_004fb180(r, g, b)` and stores its answer's low byte at `DAT_007befbb`; plain `RET` with EAX holding the unmasked answer | no counterpart (the UI colour cache of char-panel.md's stamina bar) |

## Disassembly

```
00497270  push 0x4c             ; b of the gold RGB triple
00497272  push 0xc0             ; g
00497277  push 0xf4             ; r
0049727c  call 0x4fb180         ; nearest-palette search over the 0x100-entry palette at 0x81e668
00497281  mov [0x7befbb],al     ; cache the index low byte
00497286  ret
```

Stock bytes: `6a 4c 68 c0 00 00 00 68 f4 00 00 00 e8 ff 3e 06 00 a2 bb ef 7b 00 c3`
(read from the image on 2026-12-23). The search reads three stack words and cleans them
itself (`RET 0xc`, `Disasm 0x4fb180 0x4fb260`): it forwards the bytes in reverse to
`FUN_00605210` against the palette at `0x81e668` with a 0x100 bound, which automap.md
documents as the nearest-palette colour search.

## What DAT_007befbb feeds

char-panel.md documents the stamina bar (`FUN_004975b0`) colouring itself red (ff,0,0),
gold (f4,c0,4c) and blue (0,0,ff) through `FUN_004fb180`. XrefsTo on the data (2026-12-23)
lists this cache write plus the bar's own: it recomputes the same gold index into the same
byte at `0x49760e` and reads it back with a `MOVZX` at `0x49761d` to draw the bar — so
this function is what primes the byte before the bar ever runs, and the bar's own recompute
is why a stale value cannot survive an act load either.

## The call sites

XrefsTo on 2026-12-23 lists two sites, both rerunning the UI palette colour setups:
`0x452149` inside `d2d_ui_colours_init` (`FUN_00452130`, unnamed-frontier.md) at UI init,
and `0x4547fc` inside `d2d_loading_screen_end` (`FUN_004547b0`, names.tsv), which loading-
screen.md describes as rerunning the palette colour setups after an act palette swap.

## How the oracle checks it

`tools/emu/stamina_gold_colour_index.py` hooks the search to answer with a chosen index —
the fixed answers carry distinct low bytes and non-zero high halves, so a byte taken from
the wrong half or a lost high half shows — reseeds `DAT_007befbb` per case, runs the stock
body natively and compares the logged (r, g, b) triple, the stored byte, EAX, the other
registers and ESP against a model transcribed from the twenty-three bytes. Sixteen
mutations cover a dropped or doubled search call, swapped or zeroed colour arguments, an
unstored byte, a high-half or inverted store, a lost or truncated answer and off-by-one
`ret` shapes on the registers.