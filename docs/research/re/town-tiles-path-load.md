# town_tiles_path_load — FUN_00641f60 (game.exe 1.14d)

`FUN_00641f60` opens the tile set of one act's town. It takes a single thiscall pointer in
ECX — an act, the 0x48c-byte allocation `drlg.md`'s start-up passage describes — and makes no
ESP adjustment:

```asm
00641f74  PUSH 0x103                       ; buffer length
00641f79  LEA EAX,[EBP - 0x107]            ; the path bytes
00641f84  MOV byte ptr [EBP - 0x108],0     ; and the byte before them
00641f8b  CALL FUN_00681ef0                ; memset(EBP-0x107, 0, 0x103)
00641f90  MOVZX EAX,byte ptr [ESI + 0x480] ; the act's kind byte
00641f9d  JZ 0x00641fcf                    ; 0 -> the string at 0x6eb280
00641f9f  SUB EAX,0x1 / JZ 0x00641fbc      ; 1 -> the one at 0x6eb2a0
00641fa4  SUB EAX,0x1 / JNZ 0x00641ff9     ; 2 -> the one at 0x6eb2c0; else nothing
00641fe0  CALL dword ptr [0x6cc468]        ; wsprintfA(EBP-0x108, that string, "DATA\GLOBAL")
00641ff0  ADD ESI,0xc                      ; the act's words at +0xc
00641ff4  CALL FUN_00604a40                ; (table = act+0xc, name = the buffer)
```

The three format strings, read from game.exe at those addresses, are
`%s\Tiles\Act1\Town\Floor.dt1`, `%s\Tiles\Act2\Town\Ground.dt1` and
`%s\Tiles\ACT3\Kurast\sets.dt1`, and `0x6d4118` holds `DATA\GLOBAL`, so the path built is
that act's town tile set under the game's own data folder. A kind byte of 3 or more, 255 for
instance, leaves the function with nothing done but the clearing.

The kind byte is the act number rather than a difficulty. The caller writes it: `XrefsTo` on
2026-12-22 lists one call site, `0x642f1c` inside `FUN_00642da0`, which stores its `DL`
argument at `[act+0x480]` (0x642df6) and then calls FUN_00641f60, FUN_0061b7e0 (`act_status_lists_init`)
and `FUN_00678ad0` with that same byte in `DL` (0x642f2c), the act's layout choice drlg.md
reads. The one place drlg.md names this field is its note that act 5's River of Flame skips
two calls when act +0x480 reads 4, which is a kind no branch here answers.

Its callee is the lvltypes helper: `FUN_00604a40` takes the table in its first argument and
the name in its second (datatbls.md shows it per lvltypes row). Read at 0x604a40..0x604b20,
it reports a null table or a null name through `FUN_00408090` and `FUN_00408a60` — the lines
it pushes are 0x1c and 0x1d — scans its first argument for the first clear of 32 dwords,
reports line 0x2a when a table with no clear word reaches the end of that scan, and calls
`FUN_00600790(&table[i], name)`. dt1.md traces `FUN_00600790` as reading a DT1 by name into
the cache node its first argument points at, so this is one act's town tile set placed in the
first free word of the act's own list.

## Oracle

`tools/emu/town_tiles_path_load.py` runs game.exe 1.14d's own code over a prefilled act and
records what `FUN_00600790` is handed — the table index its first argument names and the path
string beside it — together with the clearing at the top of the function. The native
wsprintfA is Emu's formatter, so the buffer's bytes are not checked; the model rebuilds the
path from the kind byte and the address of the chosen string instead.

Six fixed cases cover kind 0 with a clear first word, kinds 1 and 2 each behind a different
table, kinds 3 and 255 which take nothing, and a table whose only clear word is the last; the
clearing is compared in each. Twelve mutants are planted in the model:
`the_kind_byte_comes_from_another_offset`, `the_case_for_two_does_nothing`,
`the_case_for_one_uses_the_act1_path`, `the_archive_name_is_another_string`,
`the_table_starts_at_another_offset`, `the_table_count_is_one_shorter`,
`the_first_clear_entry_is_taken_from_the_end`,
`the_search_takes_the_first_entry_whatever_it_holds`, `the_loader_goes_without_the_path`,
`the_call_is_made_for_every_kind`,
`the_dispatch_takes_any_nonzero_byte_as_one_case` and
`the_buffer_length_is_another_number`. Random cases draw the same shapes, 1000 by default.

Trace date: 2026-12-22. Re-check with
`cd tools/emu && ./.venv/bin/python town_tiles_path_load.py --exe /path/to/game.exe --mutation-check`.