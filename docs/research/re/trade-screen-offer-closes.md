# A trade-screen message handled, then the close request `FUN_004897a0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x4897a0..0x4897d7` with `objdump -d`, 2026-12-09.

```text
004897a0 PUSH EBP / MOV EBP,ESP
004897a3 CMP DWORD PTR ds:0x7bcbf0,0xb          ; panel mode 0xb = the trade screen
004897aa JNE  0x4897d6                          ; any other mode: do nothing
004897ac MOV EAX,[EBP+8] / PUSH EAX            ; the record
004897b0 MOV DWORD PTR [EAX+0x18],0x1          ; handled
004897b7 MOV DWORD PTR [EAX+0x1c],0x0          ; result
004897be CALL FUN_00420290                     ; marks the message handled and hands it on
004897c3 MOV ECX,0x5
004897c8 CALL ui_flag_get                      ; reads [ECX*4 + 0x7a27c0] = 0x7a27d8
004897cd TEST EAX,EAX / JNE 0x4897d6            ; a set flag: stop here
004897d1 CALL FUN_004b8cb0                     ; the trade close request
004897d6 POP EBP / RET 0x4
```

Fifty-eight bytes, one stack argument (ret 0x4), two conditions and two callees. The panel-mode compare is the
same as in `trade_screen_record_handled` (`FUN_00489770`) and net-packets.md/menu.md read the value 0xb as the
trade screen; the second condition reads UI flag 5 after the notify has already gone out, and net-packets.md
"the chat edit box" ties that index to the box being open.

`FUN_004b8cb0` is argumentless and needs the packet layer: net-packets.md "The trade close wait" describes it as
sending C->S 0x4f with 2 (close) unconditionally, then — only while the trade state `DAT_007c0e7c` isn't already
7 — setting a byte `DAT_007c0e74`, the tick and the state to 7. Its own behaviour is covered by
`tools/emu/trade_close.py`.

```sh
cd tools/emu
.venv/bin/python trade_screen_offer_closes.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004897a0` | `trade_screen_offer_closes` | One stack argument (ret 0x4), a message record. When `DAT_007bcbf0` equals `0xb`: sets `+0x18` = 1 and `+0x1c` = 0, calls `FUN_00420290(record)`, then reads UI flag 5 through `ui_flag_get` and calls the argumentless `FUN_004b8cb0()` only when that word is 0. For any other panel mode neither field changes and no call is made. XrefsTo: 0 direct sites (measured 2026-12-09) | no counterpart found in the tree |

## What belongs to it

The flag being tested before the close is worth keeping apart from the notify. A message on the trade screen
with the chat box open still comes back marked handled, yet the window stays as it was: the pair of writes plus
the hand-on is unconditional inside mode 0xb, and only the outgoing request depends on the second word.

`trade_screen_record_handled` (`FUN_00489770`) is the same body without that last clause, so this function is
where a handled trade-screen message also asks the peer to close. `panel_mode_state_reset` (`FUN_00488910`) uses
the same `ui_flag_get(5)` test in front of its work; both read the word through `ui_flag_get` at
`[ECX*4 + 0x7a27c0]`.

The result field is again 0, as in `syscmd_handled_gate` and `clear_messages_handler`, while
`panel_key_nonrepeat_action` leaves it at 1 — a caller reading the two fields back can tell which handler ran.

## Oracle

`tools/emu/trade_screen_offer_closes.py` hooks `FUN_00420290` with its one argument and replaces
`FUN_004b8cb0` with a stand-in that records the call, so what is checked here is the ordering of notify then
close rather than the contents of the packet. The chat flag word belongs to `ui_flag_get`, which is left running
and fed directly at its table address; that keeps the test on this function's compare instead of on the helper.

Cases pair panel mode 0xb with the flag word 0 and 1 against refusals on 0xa, 0xc and 0xe, and five mutants are
planted: a gate widened to also accept `0xc`, the handled write dropped, the result stored as 1 instead of 0,
the notify call dropped, and the flag test dropped so the close goes out with the box open. Each is caught at
`--count 1` as well as on the default run.