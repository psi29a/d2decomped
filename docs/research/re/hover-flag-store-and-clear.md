# FUN_004898d0 — `hover_flag_store_and_clear`

The hover gate the UI panels set around themselves. ECX the flag, EAX carries
whatever the caller held, plain `RET`, no stack arguments. `DAT_00721e34` takes
ECX and `FUN_004873a0` — the char-panel box-table walk units.md describes —
compares it against 0 at 0x4873c0 and skips its body when the flag is clear, so
this store is what turns the hover lookup on or off. With the flag clear the
reset runs in the same call: the six highlight dwords `0x721e3c..0x721e50` take
`-1` (the `OR EAX,-1` idiom names.tsv records for `panel_mode_state_reset` and
`cube_screen_close_request`) and the four hover dwords `0x7bcbe4`, `0x7bcbe8`,
`0x7bcbf4` and `0x7bcbf8` take 0 — the ten dwords `clear_hover_state`
(`FUN_004879d0`) resets on a removed unit. A nonzero flag stores itself and
leaves those ten dwords untouched.

## The disassembly (0x4898d0..0x489915)

| Address  | Instruction                        | Role                                                      |
|----------|------------------------------------|-----------------------------------------------------------|
| 0x4898d0 | `XOR EDX,EDX` / `CMP ECX,EDX`      | the flag against 0                                         |
| 0x4898d4 | `MOV [0x721e34],ECX`               | the flag lands in `DAT_00721e34`, on both legs              |
| 0x4898da | `JNZ 0x489915`                     | a nonzero flag returns here                                 |
| 0x4898dc | `OR EAX,0xffffffff`                | `-1`, whatever EAX held on the way in                        |
| 0x4898df | `MOV [0x721e3c..0x721e50],EAX`     | six stores, the highlight block                             |
| 0x4898fd | `MOV [0x7bcbe4],EDX`               | the hover dwords take 0: `0x7bcbe4`, `0x7bcbe8`,             |
|          | (and `0x7bcbf4`, `0x7bcbf8`)       | `0x7bcbf4`, `0x7bcbf8` — note the gap at `0x7bcbf0`          |
| 0x489915 | `RET`                              | void at the call sites                                      |

`XrefsTo 0x4898d0` lists three call sites, measured 2026-12-14: 0x4b7cea in
`d2d_dialog_open` (`FUN_004b7cd0`, ECX 0 after `XOR ECX,ECX`), 0x4b7ec4 in
`FUN_004b7eb0` (the box builder, ECX 0) and 0x4b8064 in `FUN_004b8020` (the
dialog close, ECX 1, which re-enables the hover without clearing the block).
The callers ignore EAX; on the clearing leg the body leaves `-1` in it.

The four hover dwords are not one contiguous run: `0x7bcbf0` sits between
`0x7bcbe8` and `0x7bcbf4`, and that dword is the panel mode menu.md and
npc-menu.md read (`0xc` the stash, `0xe` the cube, `0xb` the trade screen).
Clearing a span would take the panel mode with it.

## The oracle

`tools/emu/hover_flag_store_and_clear.py` seeds the eleven writable dwords (the
flag, six highlights and four hover values) and the five guard dwords outside
the two blocks — `0x721e38`, `0x721e54`, `0x7bcbec`, `0x7bcbf0` and `0x7bcbfc` —
sixteen watched addresses, with random values, calls the function with a
random flag and a random EAX, and compares them against a model computed from
those seeds. The guards make a write that runs past an edge show up even when
the values inside the blocks are right. It also checks the
returned EAX, the preserved EBX/ESI/EDI/EBP/ECX, `ESP` after the plain `RET`
and the stop at `RET_MAGIC`. Run it as `cd tools/emu && .venv/bin/python
hover_flag_store_and_clear.py --exe <game.exe> --mutation-check`: `ok: 32 cases
for FUN_004898d0 hover_flag_store_and_clear` with 12 `caught` lines and
`mutants ok`, and the same 12 at `--count 1` (`ok: 7 cases`). The mutants
`flag_not_stored`, `gate_inverted` and `clear_on_every_call` bend the gate;
`highlight_value_zero`, `highlight_short_by_one`, `highlight_base_off` and
`highlight_covers_seventh` bend the highlight block; `hover_value_one`,
`hover_short_by_one`, `hover_contiguous_range` and `hover_dwords_kept` bend the
hover dwords, the last pair through the guard at `0x7bcbec`/`0x7bcbf0`; and
`eax_result_not_forced` keeps the caller's EAX on the clearing leg.

Fixed cases cover a clear from a dirty block, a clear of a block already at its
reset values, clears with EAX of `-1` and 0, and flag stores of 1, 2 and
`0x7FFFFFFF`.