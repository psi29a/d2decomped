# The tooltip colour index store, `FUN_004ab2f0`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x4ab2f0 0x4ab320`, `Disasm 0x4fb180 0x4fb1a0`, `Disasm
0x4ab310 0x4ab360` and `XrefsTo 0x4ab2f0` / `XrefsTo 0x7c0c50` on 2026-12-22.
The oracle is `tools/emu/skilltree_tooltip_colour_index.py`; it runs game.exe's
own code with the search hooked:

```sh
cd tools/emu && .venv/bin/python skilltree_tooltip_colour_index.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004ab2f0` | `skilltree_tooltip_colour_index` | Seventeen bytes: pushes three zeros, calls the nearest-palette search FUN_004fb180 with black (R=G=B=0), stores the palette index it answers in AL into DAT_0x7c0c50; one `cc` up to 0x4ab310 | no counterpart in d2d (not compared) |

## The seventeen bytes

```
PUSH 0x0                   ; 6a 00
PUSH 0x0                   ; 6a 00
PUSH 0x0                   ; 6a 00
CALL 0x004fb180            ; e8 85 fe 04 00
MOV byte ptr [0x7c0c50],AL ; a2 50 0c 7c 00
RET                        ; c3
```

FUN_004fb180 is the nearest-palette search automap.md:207 describes — "a
nearest-palette search", its arguments (R, G, B) per that page's reading, the
same call making the stamina bar's gold and the portraits' green. Disassembled
at `0x4fb180..0x4fb1a0` on 2026-12-22 it reads its three byte parameters off
the stack (`MOVZX` from `[EBP+0xc]`, `[EBP+0x10]` and `[EBP+0x8]`) and hands
them to a table walk at FUN_00605210; emblem_colours_init's names.tsv row calls
it "the palette index nearest each RGB triple". Its callers leave no cleanup,
so it pops the three words itself — this thunk included.

## DAT_0x7c0c50

`XrefsTo 0x7c0c50` on 2026-12-22 lists three sites, each in skilltree code:
this function writes it; skilltree_tooltip_draw (FUN_004ab310, names.tsv)
writes it again at `0x4ab33d` — Disassembled at `0x4ab310..0x4ab360` on
2026-12-22, that draw also pushes three zeros and calls the same search — and
reads it back at `0x4ab47c` for its tooltip box. names.tsv's row for the draw
already reads "a box (d2d_gfx_rect_size_draw, colour FUN_004fb180)".

## Callers

`XrefsTo 0x4ab2f0` on 2026-12-22 lists two sites: `0x4547f2` in
d2d_loading_screen_end (FUN_004547b0, names.tsv — one of "the colour setups"
its row lists at the end of a loading screen) and `0x45213f` in ui_colours_init
(FUN_00452130, names.tsv). The tooltip colour index is therefore reset to black's
palette entry when the UI colours are initialised and again whenever a loading
screen ends.

## The oracle

The rig hooks FUN_004fb180 (the search pops its three word args), records the
event there — the entry-ESP offset (-16: three pushes plus the call's own return
word), that return word (0x4ab2fb) and the three argument words, zero — seeds
DAT_0x7c0c50 with each case's old byte, and checks the stored byte after the
call together with a scratch buffer nothing may touch, the caller's return word
at the entry `ESP`, and the registers, ESP and EIP on the way out.

`--mutation-check` plants 16 defects in the model: `target_not_called`,
`esp_off_by_four_at_target`, `ret_word_clobbered`, `argument_word_is_one`,
`slot_keeps_old_value`, `slot_takes_high_byte`, `final_eax_is_zero`,
`ecx_not_kept`, `ebx_is_zero`, `edx_is_zero`, `esi_not_kept`, `edi_is_zero`,
`ebp_is_zero_final`, `entry_word_missing`, `esp_off_by_four_after` and
`heap_written`; the run catches each of them at the default count and at
`--count 1` (both runs on 2026-12-22).