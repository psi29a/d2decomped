# Trade screen closes a record handled `FUN_00489770`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x489770..0x489795` with `objdump -d`, 2026-12-09.

```text
00489770 PUSH EBP / MOV EBP,ESP
00489773 CMP DWORD PTR ds:0x7bcbf0,0xb     ; panel mode 0xb = the trade screen
0048977a JNE  0x489793                     ; any other mode: do nothing
0048977c MOV EAX,[EBP+8] / PUSH EAX       ; the record
00489780 MOV DWORD PTR [EAX+0x18],0x1     ; handled
00489787 MOV DWORD PTR [EAX+0x1c],0x0     ; result
0048978e CALL FUN_00420290                ; hand the record on, as handled
00489793 POP EBP / RET 0x4
```

Thirty-nine bytes, one stack argument (ret 0x4), a single condition and a single call. Nothing in the body
depends on the record's contents beyond those two stores. `grep -c "call.*0x489770" /tmp/fulldis.txt` over the
whole-binary disassembly collected on 2026-12-09 returns 0, so nothing calls it directly: a table of handler
pointers reaches it, which is also how its neighbour `FUN_00488df0 mark_record_handled` is reached.

```sh
cd tools/emu
.venv/bin/python trade_screen_record_handled.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00489770` | `trade_screen_record_handled` | One stack argument (ret 0x4), a message record. When `DAT_007bcbf0` equals `0xb`, sets `+0x18` = 1 and `+0x1c` = 0 and calls `FUN_00420290(record)`; for any other panel mode the call is skipped and the record keeps whatever it arrived with. XrefsTo: 0 direct sites (measured 2026-12-09) | no counterpart found in the tree |

## What belongs to it

`DAT_007bcbf0` is the panel mode read by `panel_mode_state_reset`, `panel_key_nonrepeat_action` and
`trade_screen_region_pick`; net-packets.md and menu.md tie the value 0xb to the trade screen, so this handler
is only live while that window owns input.

Its body is `mark_record_handled` plus a mode test: the two stores and the notify in the same order, skipped
entirely elsewhere. The family it joins writes 1 into `+0x18` as its "handled" mark, with `+0x1c` holding the
handler's own result — `panel_key_nonrepeat_action` leaves that field at 1 while this one zeroes it, so a
caller reading the pair back can tell which of the two ran.

The function that follows it at `FUN_004897a0` carries this same body and adds one clause after the notify, so
this handler is the plain closing step of that pair.

## Oracle

`tools/emu/trade_screen_record_handled.py` hooks `FUN_00420290`, records the offset it receives, reads both
record fields back and returns the trace. Cases cycle `DAT_007bcbf0` over `0xb` plus four other values so the
skipped path is exercised against a record filled with sentinels: if the mode test ever let another value in,
the fields would change.

Four mutants are planted, each caught at `--count 1` as well as on the default run — a gate widened to also
accept `0xc`, the handled store dropped, the result store writing 1 (what `panel_key_nonrepeat_action` does)
and the notify call dropped.